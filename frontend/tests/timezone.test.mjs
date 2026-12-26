import test from 'node:test';
import assert from 'node:assert/strict';
import { formatUtcForZone, zonedDateTimeToUtc } from '../src/lib/timezone.js';

test('configured zone is independent of browser-style process timezone', () => {
  process.env.TZ = 'America/New_York';
  assert.equal(formatUtcForZone('2027-01-10T00:15:00Z', 'Asia/Kathmandu'), '2027-01-10T06:00');
  assert.equal(zonedDateTimeToUtc('2027-01-10T06:00', 'Asia/Kathmandu'), '2027-01-10T00:15:00.000Z');
});
