import test from 'node:test';
import assert from 'node:assert/strict';
import {
  notificationPermissionStatus,
  notifyWithApi,
  withReminderLock,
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
