// Utility Functions: js/utils.js
// Contains helper functions for date/time formatting and the crucial conflict detection logic.

import { getAllEvents, getResourceAllocations } from './data_store.js';

/**
 * Formats a UTC datetime string (YYYY-MM-DDTHH:MM) into a readable local date and time string.
 * @param {string} dtString - The datetime string.
 * @returns {string} Formatted string, e.g., "Dec 11, 2025 at 10:00 AM"
 */
export function formatDateTime(dtString) {
    if (!dtString) return 'N/A';
    try {
        const date = new Date(dtString);
        if (isNaN(date)) return 'Invalid Date';

        const options = {
            year: 'numeric',
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        };
        return date.toLocaleDateString('en-US', options);
    } catch (e) {
        console.error("Error formatting date:", e);
        return dtString;
    }
}

/**
 * Calculates the total duration of an event in hours.
 * @param {string} start - Start time string.
 * @param {string} end - End time string.
 * @returns {number} Duration in hours.
 */
export function calculateDurationHours(start, end) {
    const startTime = new Date(start).getTime();
    const endTime = new Date(end).getTime();

    if (isNaN(startTime) || isNaN(endTime) || endTime <= startTime) {
        return 0;
    }

    const diffMs = endTime - startTime;
    // Convert milliseconds to hours (1000 ms/s * 60 s/min * 60 min/hr)
    const hours = diffMs / (1000 * 60 * 60);

    // Return rounded to 2 decimal places
    return parseFloat(hours.toFixed(2));
}

/**
 * --- Conflict Detection Logic ---
 * Checks if a specific resource allocation for an event causes a conflict with other events.
 *
 * @param {string} eventId - The ID of the event being checked/created/edited.
 * @param {string} resourceId - The ID of the resource allocated.
 * @param {string} checkStartTime - Start time of the event being checked (ISO datetime string).
 * @param {string} checkEndTime - End time of the event being checked (ISO datetime string).
 * @returns {Promise<{isConflict: boolean, conflictingEvent: Object | null}>}
 */
export async function checkResourceConflict(eventId, resourceId, checkStartTime, checkEndTime) {
    const allEvents = await getAllEvents();
    const resourceAllocations = await getResourceAllocations(resourceId);

    const checkStart = new Date(checkStartTime).getTime();
    const checkEnd = new Date(checkEndTime).getTime();

    // Edge case: Start time must be before End time
    if (checkEnd <= checkStart) {
        return { isConflict: true, conflictingEvent: { title: "Invalid Time Slot (End before Start)" } };
    }

    for (const allocation of resourceAllocations) {
        // Skip checking the event against itself if we are editing an existing event
        if (allocation.event_id === eventId) {
            continue;
        }

        const conflictingEvent = allEvents.find(e => e.event_id === allocation.event_id);

        if (conflictingEvent) {
            const conflictStart = new Date(conflictingEvent.start_time).getTime();
            const conflictEnd = new Date(conflictingEvent.end_time).getTime();

            // Core Overlap Logic:
            // Two intervals [A, B] and [C, D] overlap if and only if
            // A < D AND C < B
            //
            // checkStart < conflictEnd  (The event being checked starts before the other event ends)
            // AND
            // conflictStart < checkEnd  (The other event starts before the event being checked ends)

            if (checkStart < conflictEnd && conflictStart < checkEnd) {
                // Conflict detected (handles partial, nested, and identical overlaps)
                return {
                    isConflict: true,
                    conflictingEvent: conflictingEvent
                };
            }
        }
    }

    return { isConflict: false, conflictingEvent: null };
}