// JWT Authentication Helper Functions

// Store JWT token in localStorage
function setAuthToken(token) {
    if (token) {
        localStorage.setItem('access_token', token);
    }
}

// Get JWT token from localStorage
function getAuthToken() {
    return localStorage.getItem('access_token');
}

// Remove JWT token from localStorage
function removeAuthToken() {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
}

// Get authorization header for API requests
function getAuthHeader() {
    const token = getAuthToken();
    if (token) {
        return {
            'Authorization': `Bearer ${token}`,
            'Content-Type': 'application/json'
        };
    }
    return {
        'Content-Type': 'application/json'
    };
}

// Fetch wrapper that automatically includes JWT token
async function authenticatedFetch(url, options = {}) {
    const token = getAuthToken();
    
    // Merge headers
    const headers = {
        'Content-Type': 'application/json',
        ...options.headers
    };
    
    // Add Authorization header if token exists
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }
    
    // Make the request
    const response = await fetch(url, {
        ...options,
        headers: headers,
        credentials: 'include'  // Include cookies for cookie-based auth fallback
    });
    
    // If unauthorized, try to refresh token
    if (response.status === 401) {
        const refreshed = await refreshToken();
        if (refreshed) {
            // Retry the request with new token
            if (refreshed) {
                headers['Authorization'] = `Bearer ${getAuthToken()}`;
            }
            return fetch(url, {
                ...options,
                headers: headers,
                credentials: 'include'
            });
        } else {
            // Refresh failed, redirect to login
            removeAuthToken();
            window.location.href = '/login';
        }
    }
    
    return response;
}

// Refresh access token using refresh token
async function refreshToken() {
    try {
        const refreshTokenValue = localStorage.getItem('refresh_token');
        if (!refreshTokenValue) {
            return false;
        }
        
        const response = await fetch('/api/refresh-token', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${refreshTokenValue}`
            },
            credentials: 'include'
        });
        
        if (response.ok) {
            const data = await response.json();
            if (data.access_token) {
                setAuthToken(data.access_token);
                if (data.refresh_token) {
                    localStorage.setItem('refresh_token', data.refresh_token);
                }
                return true;
            }
        }
        return false;
    } catch (error) {
        console.error('Error refreshing token:', error);
        return false;
    }
}

// Handle login response and store tokens
function handleLoginResponse(data) {
    if (data.access_token) {
        setAuthToken(data.access_token);
        if (data.refresh_token) {
            localStorage.setItem('refresh_token', data.refresh_token);
        }
        return true;
    }
    return false;
}

// Check if user is authenticated
function isAuthenticated() {
    return !!getAuthToken();
}

// Export functions for use in other scripts
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        setAuthToken,
        getAuthToken,
        removeAuthToken,
        getAuthHeader,
        authenticatedFetch,
        refreshToken,
        handleLoginResponse,
        isAuthenticated
    };
}
