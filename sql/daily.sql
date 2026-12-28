SELECT f.city, d.city_name, f.utc_date, COUNT(*) AS forecast_hours,
       COUNT(f.temp_c) AS temperature_hours, MAX(f.temp_c) AS high_c, MIN(f.temp_c) AS low_c,
       COUNT(f.humidity) AS humidity_hours, ROUND(AVG(f.humidity), 2) AS mean_humidity,
       COUNT(f.rain_mm) AS rain_hours,
       CASE WHEN COUNT(f.rain_mm) = 24 THEN ROUND(SUM(f.rain_mm), 2) END AS full_day_rain_mm
FROM hourly_fact AS f
JOIN city_dim AS d ON f.city = d.city
GROUP BY f.city, d.city_name, f.utc_date
