SELECT
  balance_id,
  game_id,
  created_at,
  balance,
  meta,
  input,
  counted,
  uncount
FROM experimental_balance_log
WHERE posted = true
  AND input IS NOT NULL
  AND counted = true
  AND COALESCE(uncount, false) = false
-- Optional created_at filters are injected by scripts/export_balances.py before ORDER BY.
ORDER BY created_at;
