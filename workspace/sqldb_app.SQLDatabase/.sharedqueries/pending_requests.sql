SELECT request_id, upn, user_group, requested_at
FROM app.access_request
WHERE status = 'pending'
ORDER BY requested_at;
