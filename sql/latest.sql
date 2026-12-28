WITH revisions AS (
    SELECT c.city, h.valid_hour, c.capture_id, c.captured_at, h.temp_c, h.humidity, h.rain_mm,
           ROW_NUMBER() OVER (
               PARTITION BY c.city, h.valid_hour
               ORDER BY c.captured_at DESC, c.capture_id DESC
           ) AS revision
    FROM silver_hour AS h
    JOIN silver_capture AS c ON c.capture_id = h.capture_id
)
SELECT city, valid_hour, SUBSTR(valid_hour, 1, 10) AS utc_date,
       capture_id, captured_at, temp_c, humidity, rain_mm
FROM revisions
WHERE revision = 1
