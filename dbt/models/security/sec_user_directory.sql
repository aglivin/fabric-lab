select user_id, upn
from {{ ref('stg_user_directory') }}
