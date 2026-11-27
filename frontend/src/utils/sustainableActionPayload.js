export const TRANSPORT_ACTIONS = new Set([
  'metro_transit_swap',
  'carpool_commute',
  'walk_short_trip',
]);

export function defaultFormForAction(actionId) {
  if (TRANSPORT_ACTIONS.has(actionId)) {
    return {
      trips_or_occurrences: '1',
      distance_km: '',
      replaced_mode: 'petrol_car',
      chosen_mode: 'metro',
      duration_minutes: '',
    };
  }
  if (actionId === 'no_vehicle_idling') {
    return {
      trips_or_occurrences: '1',
      duration_minutes: '',
      replaced_mode: 'petrol_car',
    };
  }
  return {
    trips_or_occurrences: '1',
    duration_minutes: '',
  };
}

/**
 * Validates user inputs and builds an action-specific payload for POST /api/impact/log.
 * Returns { error } on validation failure or { payload } on success.
 * Never injects hardcoded 10 km / petrol_car / metro defaults for non-transport actions.
 */
export function buildActionLogPayload(actionId, form) {
  const occurrences = Number(form?.trips_or_occurrences);
  if (!Number.isInteger(occurrences) || occurrences < 1 || occurrences > 1000) {
    return { error: 'Enter a whole number of occurrences between 1 and 1000.' };
  }

  const payload = {
    action_id: actionId,
    trips_or_occurrences: occurrences,
  };

  if (TRANSPORT_ACTIONS.has(actionId)) {
    const dist = Number(form?.distance_km);
    if (form?.distance_km === '' || form?.distance_km == null || !Number.isFinite(dist) || dist < 0 || dist > 500) {
      return { error: 'Enter your actual trip distance in km (0 to 500).' };
    }
    if (!form?.replaced_mode || !form?.chosen_mode) {
      return { error: 'Select both your replaced mode and chosen mode.' };
    }
    payload.distance_km = dist;
    payload.replaced_mode = form.replaced_mode;
    payload.chosen_mode = form.chosen_mode;
    if (form.duration_minutes !== '' && form.duration_minutes != null) {
      const dur = Number(form.duration_minutes);
      if (!Number.isFinite(dur) || dur < 0 || dur > 1440) {
        return { error: 'Duration must be between 0 and 1440 minutes.' };
      }
      payload.duration_minutes = dur;
    }
    return { payload };
  }

  if (actionId === 'no_vehicle_idling') {
    const dur = Number(form?.duration_minutes);
    if (form?.duration_minutes === '' || form?.duration_minutes == null || !Number.isFinite(dur) || dur <= 0 || dur > 1440) {
      return { error: 'Enter actual idling minutes avoided (> 0 to 1440 min).' };
    }
    payload.duration_minutes = dur;
    payload.replaced_mode = form?.replaced_mode || 'petrol_car';
    return { payload };
  }

  const dur = Number(form?.duration_minutes);
  if (form?.duration_minutes === '' || form?.duration_minutes == null || !Number.isFinite(dur) || dur < 0 || dur > 1440) {
    return { error: 'Enter duration in minutes per occurrence (0 to 1440 min) to quantify mitigated exposure time.' };
  }
  payload.duration_minutes = dur;
  return { payload };
}
