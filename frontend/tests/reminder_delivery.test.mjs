import test from 'node:test';
import assert from 'node:assert/strict';
import {
  notificationPermissionStatus,
  notifyWithApi,
  withReminderLock,
  runReminderDeliveryFlow,
  runReminderPollingCycle,
} from '../src/lib/reminder_delivery.js';

test('notification permission states', () => {
  assert.equal(notificationPermissionStatus(undefined), 'unsupported');
  assert.equal(notificationPermissionStatus({ permission: 'granted' }), 'granted');
  assert.equal(notificationPermissionStatus({ permission: 'denied' }), 'denied');
  assert.equal(notificationPermissionStatus({ permission: 'default' }), 'default');
});

test('notification API unavailable and constructor failure', () => {
  assert.throws(() => notifyWithApi(undefined, 'Reminder'), /unsupported/);
  const constructorFailure = function () { throw new Error('constructor failed'); };
  constructorFailure.permission = 'granted';
  assert.throws(
    () => notifyWithApi(
      { permission: 'granted', Notification: constructorFailure },
      'Reminder',
    ),
    /constructor failed/,
  );
});

test('web locks serialize duplicate polling across tabs', async () => {
  let active = 0;
  let maximum = 0;
  let tail = Promise.resolve();
  const locks = {
    async request(_key, callback) {
      const run = async () => {
        active += 1;
        maximum = Math.max(maximum, active);
        await Promise.resolve();
        try { return await callback(); } finally { active -= 1; }
      };
      const operation = tail.then(run, run);
      tail = operation.catch(() => {});
      return operation;
    },
  };
  await Promise.all([
    withReminderLock({ navigator: { locks } }, 'reminder-1', async () => {}),
    withReminderLock({ navigator: { locks } }, 'reminder-1', async () => {}),
  ]);
  assert.equal(maximum, 1);
});

test('permission prevents claims and notification flow', async () => {
  const denied = { permission: 'denied', Notification: function () {} };
  const result = await runReminderDeliveryFlow({
    notificationApi: denied,
    reminder: { id: 1, title: 'No', description: '' },
    claim: { claimed: true, claim_token: 'token' },
    finalize: async () => ({ success: true }),
    release: async () => ({ success: true }),
  });
  assert.equal(result.status, 'permission-not-granted');
});

test('successful notification is finalized', async () => {
  let finalized = false;
  const result = await runReminderDeliveryFlow({
    notificationApi: { permission: 'granted', Notification: function () {} },
    reminder: { id: 1, title: 'Yes', description: '' },
    claim: { claimed: true, claim_token: 'token' },
    finalize: async () => {
      finalized = true;
      return { success: true };
    },
    release: async () => ({ success: true }),
  });
  assert.equal(result.status, 'delivered');
  assert.equal(finalized, true);
});

test('notification failure releases matching lease', async () => {
  let releasedToken = null;
  const constructorFailure = function () { throw new Error('failed'); };
  const result = await runReminderDeliveryFlow({
    notificationApi: { permission: 'granted', Notification: constructorFailure },
    reminder: { id: 1, title: 'Retry', description: '' },
    claim: { claimed: true, claim_token: 'matching-token' },
    finalize: async () => ({ success: true }),
    release: async (_id, token) => {
      releasedToken = token;
      return { success: true };
    },
  });
  assert.equal(result.status, 'notification-failed');
  assert.equal(releasedToken, 'matching-token');
});

test('finalization failure is not success and unacquired reminder does not notify', async () => {
  let notified = false;
  const notAcquired = await runReminderDeliveryFlow({
    notificationApi: {
      permission: 'granted',
      Notification: function () { notified = true; },
    },
    reminder: { id: 1, title: 'Skip', description: '' },
    claim: { claimed: false, claim_token: null },
    finalize: async () => ({ success: true }),
    release: async () => ({ success: true }),
  });
  assert.equal(notAcquired.status, 'not-acquired');
  assert.equal(notified, false);

  const failed = await runReminderDeliveryFlow({
    notificationApi: { permission: 'granted', Notification: function () {} },
    reminder: { id: 2, title: 'Finalize failed', description: '' },
    claim: { claimed: true, claim_token: 'token' },
    finalize: async () => ({ success: false, reason: 'lease_expired' }),
    release: async () => ({ success: true }),
  });
  assert.equal(failed.status, 'finalization-failed');
});

test('production polling cycle does not report unsuccessful finalization', async () => {
  const results = await runReminderPollingCycle({
    due: [{ id: 1, title: 'One', description: '' }],
    notificationApi: { permission: 'granted', Notification: function () {} },
    withLock: async (_key, callback) => callback(),
    claim: async () => ({
      claimed: true,
      claim_token: 'owned-token',
      reminder: { id: 1, title: 'One', description: '' },
    }),
    finalize: async () => ({ success: false, reason: 'lease_expired' }),
    release: async () => ({ success: true }),
  });
  assert.equal(results[0].status, 'finalization-failed');
});

test('production polling cycle finalization network error does not release', async () => {
  let released = false;
  const results = await runReminderPollingCycle({
    due: [{ id: 2, title: 'Two', description: '' }],
    notificationApi: { permission: 'granted', Notification: function () {} },
    withLock: async (_key, callback) => callback(),
    claim: async () => ({
      claimed: true,
      claim_token: 'owned-token',
      reminder: { id: 2, title: 'Two', description: '' },
    }),
    finalize: async () => { throw new Error('offline'); },
    release: async () => { released = true; },
  });
  assert.equal(results[0].status, 'finalization-error');
  assert.equal(released, false);
});

test('production polling cycle does not notify without successful claim', async () => {
  let notified = false;
  const NotificationConstructor = function () { notified = true; };
  const results = await runReminderPollingCycle({
    due: [{ id: 3, title: 'Three', description: '' }],
    notificationApi: { permission: 'granted', Notification: NotificationConstructor },
    withLock: async (_key, callback) => callback(),
    claim: async () => ({
      claimed: false,
      claim_token: null,
      reminder: { id: 3, title: 'Three', description: '' },
    }),
    finalize: async () => ({ success: true }),
    release: async () => ({ success: true }),
  });
  assert.equal(results[0].status, 'not-acquired');
  assert.equal(notified, false);
});
