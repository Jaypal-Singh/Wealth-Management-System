import { useState, useEffect, useCallback } from 'react';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';

/**
 * usePortfolio — fetches holdings + summary from backend
 * Pass userId if auth middleware is not yet active.
 */
export function usePortfolio(userId) {
    const [holdings, setHoldings] = useState([]);
    const [summary, setSummary] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);

    const fetchPortfolio = useCallback(async () => {
        if (!userId) return;
        setLoading(true);
        setError(null);
        try {
            const userInfo = localStorage.getItem("userInfo");
            const user = userInfo ? JSON.parse(userInfo) : null;
            const token = user ? user.token : null;

            const headers = {};
            if (token) {
                headers['Authorization'] = `Bearer ${token}`;
            }

            const res = await fetch(`${API_BASE_URL}/api/portfolio/holdings?userId=${userId}`, {
                headers
            });

            // Check if response is OK
            if (!res.ok) {
                const text = await res.text();
                setError(`Server Error (${res.status}): ${text.slice(0, 50)}...`);
                return;
            }

            // Check if response is JSON
            const contentType = res.headers.get('content-type');
            if (!contentType || !contentType.includes('application/json')) {
                setError('Invalid response format: Expected JSON but received ' + (contentType || 'unknown'));
                return;
            }

            const json = await res.json();
            if (!json.success) {
                setError(json.message || 'Failed to load portfolio');
            } else {
                setHoldings(json.holdings ?? []);
                setSummary(json.summary ?? null);
            }
        } catch (err) {
            setError('Network error: ' + err.message);
        } finally {
            setLoading(false);
        }
    }, [userId]);

    useEffect(() => { fetchPortfolio(); }, [fetchPortfolio]);

    return { holdings, summary, loading, error, refetch: fetchPortfolio };
}
