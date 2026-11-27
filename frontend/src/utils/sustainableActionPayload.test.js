import assert from 'node:assert/strict';
import test from 'node:test';

import { buildActionLogPayload, defaultFormForAction } from './sustainableActionPayload.js';

test('certified_hepa_monitor builds exposure-only payload without transport fields', () => {
  const { payload, error } = buildActionLogPayload('certified_hepa_monitor', {
    trips_or_occurrences: '2',
    duration_minutes: '90',
  });
  assert.equal(error, undefined);
  assert.deepEqual(payload, {
    action_id: 'certified_hepa_monitor',
    trips_or_occurrences: 2,
    duration_minutes: 90,
  });
  assert.equal('distance_km' in payload, false);
  assert.equal('replaced_mode' in payload, false);
  assert.equal('chosen_mode' in payload, false);
});

test('metro_transit_swap requires explicit user distance instead of hardcoded 10 km', () => {
  const emptyForm = defaultFormForAction('metro_transit_swap');
  const missingDist = buildActionLogPayload('metro_transit_swap', emptyForm);
  assert.match(missingDist.error, /distance/i);

  const valid = buildActionLogPayload('metro_transit_swap', {
    ...emptyForm,
    trips_or_occurrences: '4',
    distance_km: '14.5',
    replaced_mode: 'two_wheeler',
    chosen_mode: 'train',
  });
  assert.equal(valid.error, undefined);
  assert.deepEqual(valid.payload, {
    action_id: 'metro_transit_swap',
    trips_or_occurrences: 4,
    distance_km: 14.5,
    replaced_mode: 'two_wheeler',
    chosen_mode: 'train',
  });
});

test('no_vehicle_idling builds duration + vehicle payload without trip distance', () => {
  const res = buildActionLogPayload('no_vehicle_idling', {
    trips_or_occurrences: '3',
    duration_minutes: '12',
    replaced_mode: 'diesel_car',
  });
  assert.equal(res.error, undefined);
  assert.deepEqual(res.payload, {
    action_id: 'no_vehicle_idling',
    trips_or_occurrences: 3,
    duration_minutes: 12,
    replaced_mode: 'diesel_car',
  });
  assert.equal('distance_km' in res.payload, false);
});
