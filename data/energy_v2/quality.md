# Chất lượng dữ liệu điện năng V2

Mỗi ô đếm **cửa sổ / chuyến / xe**. Một xe có thể đóng góp nhiều chuyến. V2 gồm lại đúng các cửa sổ BMW của bản gốc và phần bổ sung RWTH.

| Điều kiện theo trung bình 60 giây | BMW gốc | RWTH mới | V2 |
|---|---:|---:|---:|
| Tất cả | 465 / 61 / 1 | 6295 / 1224 / 9 | 6760 / 1285 / 10 |
| ≥80 km/h | 289 / 55 / 1 | 2341 / 604 / 8 | 2630 / 659 / 9 |
| ≥100 km/h | 141 / 40 / 1 | 317 / 152 / 6 | 458 / 192 / 7 |
| ≥120 km/h | 44 / 18 / 1 | 15 / 9 / 3 | 59 / 27 / 4 |
| >25 °C | 89 / 7 / 1 | 199 / 34 / 8 | 288 / 41 / 9 |
| ≥30 °C | 40 / 4 / 1 | 26 / 7 / 2 | 66 / 11 / 3 |
| ≥100 km/h và >25 °C | 29 / 4 / 1 | 7 / 3 / 1 | 36 / 7 / 2 |
| ≥100 km/h và ≥30 °C | 20 / 4 / 1 | 0 / 0 / 0 | 20 / 4 / 1 |

| Tập | km tích phân | Giờ | km/h | °C môi trường | Thiếu nhiệt độ |
|---|---:|---:|---|---|---:|
| baseline | 694.95 | 7.75 | 60.05 – 138.98 | -3.50 – 32.60 | 0 |
| rwth | 8115.54 | 104.92 | 60.00 – 124.97 | -3.89 – 34.50 | 287 |
| combined | 8810.49 | 112.67 | 60.00 – 138.98 | -3.89 – 34.50 | 287 |

## Phân tập cố định theo xe

| Tập | Tổng | ≥100 km/h | ≥100 km/h và >25 °C |
|---|---:|---:|---:|
| train | 3843 / 768 / 5 | 153 / 73 / 4 | 7 / 3 / 1 |
| calibration | 351 / 156 / 2 | 18 / 6 / 1 | 0 / 0 / 0 |
| final | 2101 / 300 / 2 | 146 / 73 / 1 | 0 / 0 / 0 |
| external | 465 / 61 / 1 | 141 / 40 / 1 | 29 / 4 / 1 |

## Đối soát đầu vào

| Nguồn | Tệp đo | Dòng đo | Chuyến đầu vào | Cửa sổ xét | Loại | Giữ | Có tái sinh | Nhãn âm |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bmw | 70 | 1094793 | 70 | 1788 | 1323 | 465 | 378 | 3 |
| rwth | 9 | 5309118 | 15004 | 9305 | 3010 | 6295 | 4490 | 20 |

| Nguồn | Đơn vị loại và lý do | Số lượng |
|---|---|---:|
| bmw | window_mean_speed | 59 |
| bmw | window_motion | 1264 |
| rwth | trip_insufficient_field | 1178 |
| rwth | trip_no_qualified_window | 10971 |
| rwth | trip_odometer | 4 |
| rwth | trip_overlap_or_duplicate | 6 |
| rwth | trip_short | 1621 |
| rwth | window_above_nominal_mean | 25 |
| rwth | window_mean_speed | 2985 |

## Kiểm tra chéo RWTH

- Năng lượng (kWh) tích phân được 1149.885, cột đối chiếu 1143.647. Chênh lệch tổng +0.55%.
- Quãng đường (km) tích phân được 8115.544, cột đối chiếu 7661.000. Chênh lệch tổng +5.93%.
- 249 đoạn liên tục từ 5 km có tổng 1590.63 km theo tốc độ và 1501.00 km theo công-tơ-mét. Chưa hiệu chỉnh sai lệch.

## Số cửa sổ khuyết theo cột

| Cột | BMW | RWTH | V2 |
|---|---:|---:|---:|
| ac_kw | 0 | 6295 | 6295 |
| accel_ms2 | 0 | 0 | 0 |
| ambient_c | 0 | 287 | 287 |
| battery_c | 0 | 6295 | 6295 |
| capacity_kwh | 465 | 0 | 465 |
| decel_ms2 | 0 | 0 | 0 |
| discharge_a | 0 | 0 | 0 |
| distance_km | 0 | 0 | 0 |
| duration_s | 0 | 0 | 0 |
| elevation_delta_m | 0 | 6295 | 6295 |
| extra_load_note_kg | 362 | 6295 | 6657 |
| family | 0 | 0 | 0 |
| fraction_ge100 | 0 | 0 | 0 |
| gps | 465 | 6295 | 6760 |
| heating_kw | 0 | 6295 | 6295 |
| humidity_pct | 465 | 6295 | 6760 |
| kmh | 0 | 0 | 0 |
| kmh_squared | 0 | 0 | 0 |
| kwh_100km | 0 | 0 | 0 |
| mass_kg | 465 | 0 | 465 |
| net_kwh | 0 | 0 | 0 |
| occupants | 465 | 6295 | 6760 |
| odometer_delta_km | 465 | 0 | 465 |
| payload_kg | 465 | 6295 | 6760 |
| power_check_kwh | 465 | 0 | 465 |
| rain_mm_h | 465 | 6295 | 6760 |
| regen_kwh | 0 | 0 | 0 |
| road_type | 465 | 6295 | 6760 |
| slope_pct | 465 | 6295 | 6760 |
| soc_end_pct | 2 | 0 | 2 |
| soc_start_pct | 1 | 39 | 40 |
| source | 0 | 0 | 0 |
| speed_sd_kmh | 0 | 0 | 0 |
| split | 0 | 0 | 0 |
| start_s | 0 | 0 | 0 |
| stopped_fraction | 0 | 0 | 0 |
| traffic_note | 427 | 6295 | 6722 |
| trip_id | 0 | 0 | 0 |
| vehicle_id | 0 | 0 | 0 |
| voltage_v | 0 | 0 | 0 |
| weather_note | 0 | 6295 | 6295 |
| wind_ms | 465 | 6295 | 6760 |

Nhiệt độ thiếu không được tính vào bất kỳ nhóm nhiệt độ nào. RWTH chưa bổ sung mẫu ≥100 km/h ở ≥30 °C. Tập final không có mẫu ≥100 km/h ở >25 °C.

[Nguồn, từ điển, giới hạn và cách tái tạo](../../docs/energy_v2.md) · [Báo cáo máy đọc được](quality.json) · [Phân tập](split.json)
