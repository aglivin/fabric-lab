select permission_id, user_id, restriction, criterion, operator, first_value, second_value
from {{ ref('stg_auth_permissions') }}
