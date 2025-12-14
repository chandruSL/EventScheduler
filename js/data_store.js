// Data Store: js/data_store.js
// This file now uses API calls to interact with the SQL database backend

const API_BASE_URL = 'http://localhost:5000/api';

// Helper function for API calls
async function apiCall(endpoint, options = {}) {
    try {
        const response = await fetch(`${API_BASE_URL}${endpoint}`, {
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            },
            ...options
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || `HTTP error! status: ${response.status}`);
        }

        return await response.json();
    } catch (error) {
        console.error(`API call failed for ${endpoint}:`, error);
        throw error;
    }
}

// --- CRUD Operations for Events ---

export async function getAllEvents() {
    try {
        const events = await apiCall('/events');
        return events || [];
    } catch (error) {
        console.error('Error fetching events:', error);
        return [];
    }
}

export async function getEventById(id) {
    try {
        return await apiCall(`/events/${id}`);
    } catch (error) {
        console.error('Error fetching event:', error);
        return null;
    }
}

export async function saveEvent(eventData) {
    try {
        const method = eventData.event_id ? 'POST' : 'POST';
        const savedEvent = await apiCall('/events', {
            method: 'POST',
            body: JSON.stringify(eventData)
        });
        return savedEvent;
    } catch (error) {
        console.error('Error saving event:', error);
        throw error;
    }
}

export async function deleteEvent(id) {
    try {
        await apiCall(`/events/${id}`, {
            method: 'DELETE'
        });
    } catch (error) {
        console.error('Error deleting event:', error);
        throw error;
    }
}

// --- CRUD Operations for Resources ---

export async function getAllResources() {
    try {
        const resources = await apiCall('/resources');
        return resources || [];
    } catch (error) {
        console.error('Error fetching resources:', error);
        return [];
    }
}

export async function getResourceById(id) {
    try {
        return await apiCall(`/resources/${id}`);
    } catch (error) {
        console.error('Error fetching resource:', error);
        return null;
    }
}

export async function saveResource(resourceData) {
    try {
        const savedResource = await apiCall('/resources', {
            method: 'POST',
            body: JSON.stringify(resourceData)
        });
        return savedResource;
    } catch (error) {
        console.error('Error saving resource:', error);
        throw error;
    }
}

export async function deleteResource(id) {
    try {
        await apiCall(`/resources/${id}`, {
            method: 'DELETE'
        });
    } catch (error) {
        console.error('Error deleting resource:', error);
        throw error;
    }
}

// --- CRUD Operations for Allocations ---

export async function getEventAllocations(eventId) {
    try {
        const allocations = await apiCall(`/allocations/event/${eventId}`);
        return allocations || [];
    } catch (error) {
        console.error('Error fetching event allocations:', error);
        return [];
    }
}

export async function getResourceAllocations(resourceId) {
    try {
        const allocations = await apiCall(`/allocations/resource/${resourceId}`);
        return allocations || [];
    } catch (error) {
        console.error('Error fetching resource allocations:', error);
        return [];
    }
}

/**
 * Sets the allocations for a single event. Overwrites previous allocations.
 * @param {string} eventId - The ID of the event.
 * @param {string[]} resourceIds - Array of resource IDs to allocate to the event.
 */
export async function setEventAllocations(eventId, resourceIds) {
    try {
        await apiCall(`/allocations/event/${eventId}`, {
            method: 'POST',
            body: JSON.stringify({ resourceIds })
        });
    } catch (error) {
        console.error('Error setting allocations:', error);
        throw error;
    }
}
