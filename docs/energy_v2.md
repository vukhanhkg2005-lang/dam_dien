# Dữ liệu điện năng V2

**Phạm vi** — Bản ngoại tuyến cho nghiên cứu tiêu hao điện và dự phòng rủi ro. Ứng dụng vẫn dùng [bản BMW gốc](energy.md) và [hiệu chỉnh gốc](risk.md). Chưa có mô hình V2. Không dùng báo cáo độ phủ để suy ra độ chính xác trên VinFast.

[Bảng kiểm tra và missingness](../data/energy_v2/quality.md) · [JSON](../data/energy_v2/quality.json) · [Nguồn và hàm băm](../data/energy_v2/manifest.json) · [Tập khóa](../data/energy_v2/split.json) · [CSV nén](../data/energy_v2/windows.csv.gz)

## Mốc đối chiếu trước nâng cấp

Baseline cố định có 465 phút từ 61 chuyến, 141 phút ở ≥100 km/h. Ba đặc trưng của Ridge là (v/100)², max(0, 20−T)/10 và max(0, T−25)/10. Chỉ 7 chuyến có cửa sổ >25 °C. Trong 29 phút đồng thời ≥100 km/h và >25 °C thuộc 4 chuyến, MAE theo từng cửa sổ là **5,475366 kWh/100 km**, làm tròn 5,48. Đây là phép tái kiểm tra dự đoán ngoài chuyến của quy trình cũ, không phải MAE mới của V2.

## Dữ liệu thực sự thu được

- **BMW i3.** Steinstraeter, Buberger và Trifonov, [Battery and Heating Data in Real Driving Cycles](https://doi.org/10.21227/6jr9-5235), 2020. Dùng lại ZIP đã khóa của dự án từ [bản sao Kaggle](https://www.kaggle.com/datasets/atechnohazard/battery-and-heating-data-in-real-driving-cycles), 36.778.460 byte. Trong 72 tệp có 70 CSV chuyến, một bảng tổng hợp và một script MATLAB. Nhóm tất cả dưới một ID BMW bảo thủ. Không suy diễn số VIN từ các tiền tố A/B. Đã kiểm tra lại từng khóa chuyến và thời điểm của 465 cửa sổ cùng tốc độ, nhiệt độ, nhãn theo độ chính xác làm tròn gốc.
- **RWTH Aachen.** Rücker, Figgener, Schoeneberger và Sauer, [dữ liệu đội xe điện](https://publications.rwth-aachen.de/record/979878), 2024, [ZIP chính thức bản 1](https://publications.rwth-aachen.de/record/979878/files/), 85.985.096 byte. SHA-256 do dự án tính sau tải, kiểm CRC trong ZIP và đọc Readme.pdf bảng 1. Có 42 tệp, gồm 41 Parquet và README. Chín tệp field_test có **5.309.118 dòng thời gian**, tách khỏi 12.575.569 dòng thử dung lượng và 85.170 dòng đường cong sạc. Con số 33,9 triệu điểm trong tài liệu không phải số hàng field_test. Không ghép các bảng thử nghiệm vào dữ liệu chạy đường.
- **KU Leuven.** Aboubacar Yasko và cộng sự, [BEV energy dynamics dataset V2](https://doi.org/10.48804/8KPDTW), 2025. [Danh mục](https://rdr.kuleuven.be/dataset.xhtml?persistentId=doi%3A10.48804%2F8KPDTW) có hai tệp, giấy phép và MD5. [DataCite](https://api.datacite.org/dois/10.48804/8KPDTW) ghi cỡ tệp qua các phiên bản. Lúc thu thập, [RDR](https://rdr.kuleuven.be/) thông báo chỉ cho truy cập nội bộ kỳ nghỉ, yêu cầu đăng nhập khi truy cập DOI và API. Chưa nhận được README hoặc ZIP, chưa kiểm được SHA-256, chưa xác minh các cột SR/LR. **Không có dòng Tesla trong V2.** Các số trong [bài báo](https://www.nature.com/articles/s41597-025-06148-5) không được cộng vào dữ liệu. Công cụ chỉ tải và kiểm MD5 khi kho mở trở lại. Cần đọc README, kiểm dấu, tần số, cột đếm và ranh giới phiên rồi lập bản mới trước khi sử dụng.
- Các bộ dữ liệu công bố theo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Ghi công và URL gốc trong manifest. Dự án đã lọc chuyển động, tích phân, rút gọn thông tin chuyến và chia theo xe. Không phát hành raw, tọa độ, ngày giờ tuyệt đối, chuỗi ghi chú tự do hoặc tên tệp chuyến. ID rút gọn từ SHA-256 dùng để nối nhóm, có thể đối chiếu ngược nếu có dữ liệu công khai ban đầu.

## Đơn vị quan sát và cách tính

1. BMW giữ lưới 10 Hz từ đầu từng tệp, 601 điểm quan sát, bước 600 mẫu. Bỏ 21.923 khoảng mẫu lẻ ở cuối các chuyến. RWTH có 27.315 hàng trip_data ở bốn mức gộp mô tả trong [bài báo, mục 2.5](https://www.sciencedirect.com/science/article/pii/S2352152X24006145). Chỉ lấy 15.004 hàng từ bốn bảng datafile. Không đếm lại bảng 20 phút, một giờ hoặc giữa hai lần sạc. Loại cả hai phía nếu ID trùng hay khoảng thời gian chồng nhau.
2. Đọc thời gian RWTH theo ngày nối tiếp MATLAB, trừ 719529 và nhân 86400. Kiểm phần sai khác khi làm tròn không quá 1 ms. Ghép cùng xe, cùng đồng hồ địa phương với starttime và duration_seconds. Kiểm công-tơ-mét đầu chuyến khi có, loại nếu sai hơn 1 km. Hai chuyến khớp giờ không có đủ số đo để kiểm bước này. Dữ liệu field_test không ghi quá trình sạc theo tác giả. Nguồn đã xử lý điền tiến một số tín hiệu, không thể nhận diện toàn bộ giá trị đã được điền.
3. Trong 4.627.701 hàng khớp chuyến RWTH có 759.502 hàng đứng yên, 1.605 thiếu tốc độ và 176.875 khoảng đứt lớn hơn 1 giây. Cắt chuỗi khi mất nhịp, trùng thời gian hoặc tốc độ ra ngoài 40–160 km/h. Bắt đầu lại từ điểm di chuyển đầu tiên. Dùng 61 điểm 1 Hz cho một phút, bước 60. Không ghép đuôi chuỗi, không nhân bản mẫu. BMW và RWTH có cách căn đầu cửa sổ khác nhau. Hai đoạn liền nhau chỉ có thể chung một điểm biên.
4. Kiểm nhịp riêng từng cửa sổ, tổng đúng 60 giây, chấp nhận dao động từng bước tối đa 20% trong bộ tích phân. Yêu cầu điện áp 200–500 V, |dòng| ≤500 A, |gia tốc| ≤12 m/s² và tốc độ trung bình 60–140 km/h. Loại thêm 25 đoạn Smart vượt **tốc độ trung bình** 125 km/h theo bảng A.10. iOn/i-MiEV dùng 130 km/h. Chính sách thận trọng này có thể loại cả chuyển động xuống dốc. Nhiệt độ thiếu hoặc ngoài miền để trống, không dùng cho nhóm có điều kiện nhiệt.
5. Cả hai nguồn dùng dòng âm lúc xả. Tính P = −U × I ở mỗi điểm, tích phân hình thang theo giây thực tế. Quãng đường (km) = ∫v dt / 3600, điện ròng (kWh) = ∫P dt / 3.600.000, nhãn = 100 × điện ròng / km. Giữ nguyên 23 nhãn âm. Tính riêng diện tích phần công suất âm kể cả khi đổi dấu giữa hai điểm. Kiểm tổng điện dương cùng chiều với giảm SoC trên các cặp đầu cuối hợp lệ. SoC không dùng để dựng lại nhãn.
6. Với RWTH, đối chiếu −Power, loại nếu lệch từng điểm vượt max(1.000 W, 5% |P|). Đây là phép kiểm nội bộ vì tác giả cũng tính Power từ U và I. Kiểm công-tơ-mét nguyên km không giảm, không nhảy hơn 1 km mỗi giây và độ lệch mỗi cửa sổ ≤1 km + 20% quãng đường. Cả hai nguồn không có bộ đếm điện độc lập được xác minh cho cửa sổ này.

**Giới hạn ETA.** Quãng đường tích phân RWTH cao hơn tổng chênh công-tơ-mét 5,93%. Trên 249 đoạn liên tục từ 5 km, hai phép tính cho 1.590,63 và 1.501,00 km. Chênh lệch không thể quy hết cho làm tròn nếu chưa kiểm thêm. Lệnh profiles chỉ kết nối các phút sát nhau cùng trip_id. 3.866 đoạn chỉ mô tả các khoảng đang di chuyển. Không ngoại suy thời gian dừng, đường đô thị, tắc đường hoặc tổng thời gian chuyến. Chưa sửa ETA và chưa nhân hệ số bù.

## Từ điển và khả năng sử dụng

M = measured, tín hiệu đo hoặc thông số được nguồn công bố trực tiếp. D = derived, tính từ nguồn. P = proxy, chỉ báo gián tiếp. U = unavailable, để trống. Ô rỗng trong CSV biểu diễn null. M ở mức nguồn vẫn có thể khuyết ở cấp cửa sổ. Xem số lượng và tỷ lệ trong quality.json theo nguồn, dòng xe và tập gộp. KU chưa có cột kiểm chứng nên toàn bộ trạng thái sử dụng của nguồn này là U.

| Cột | BMW | RWTH | Nguồn hoặc phép tính | Thời điểm và giới hạn |
|---|---|---|---|---|
| source, family | M | M | Bộ gốc và dòng xe | Biết trước, source chỉ dùng kiểm toán |
| vehicle_id, trip_id, split | D | D | Mã nhóm và quy tắc ở dưới | Chỉ nối và kiểm tra chia tập |
| start_s, duration_s, distance_km | D | D | Giây từ đầu chuyến, 60 s, tích phân tốc độ | Sau chạy, có thể xuất profile |
| kmh, kmh_squared | D | D | Trung bình theo thời gian và bình phương trung bình | Sau chạy, khác tốc độ dự kiến |
| speed_sd_kmh | D | D | Căn trung bình bình phương độ lệch theo thời gian | Sau chạy |
| accel_ms2, decel_ms2 | D | D | Phần dương và độ lớn phần âm của Δv/Δt, trung bình trên 60 s | Sau chạy, phụ thuộc tần số đo |
| stopped_fraction | D | D | Tỷ lệ thời gian dưới 1 km/h, bằng 0 do bộ lọc | Không dùng học thời gian chờ |
| fraction_ge100 | P | P | Tỷ lệ thời gian từ 100 km/h trở lên | Sau chạy, không xác nhận loại đường |
| ambient_c | M | M | Ambient Temperature hoặc Temp_Ambient, trung bình °C | Quan sát sau chạy, khác dự báo thời tiết |
| battery_c | M | U | Battery Temperature trung bình °C | Nhiệt độ pin, không thay thế môi trường |
| soc_start_pct, soc_end_pct | M | M | SoC hoặc SoC_Real tại hai biên, % | Chỉ kiểm tra, đầu cửa sổ không đồng nghĩa đầu chuyến |
| voltage_v, discharge_a | M | M | Trung bình U và −I | Chỉ kiểm toán nhãn, cấm dùng dự báo |
| net_kwh, regen_kwh, kwh_100km | D | D | Tích phân có dấu, phần thu hồi, nhãn | Sau chạy, chỉ mục tiêu và kiểm toán |
| power_check_kwh, odometer_delta_km | U | D | Tích phân −Power và chênh Odometer | Sau chạy, chỉ đối chiếu |
| mass_kg, capacity_kwh | U | M | Bảng A.10, Smart 900 kg và 17,6 kWh, iOn/i-MiEV 1.080 kg và 16 kWh | Cấu hình biết trước, không phải khối lượng có tải hoặc dung lượng hiện còn. Phần văn bản nêu 16,4 kWh, bản này dùng cột nominal của bảng |
| ac_kw, heating_kw | M | U | AirCon Power, Heating Power CAN trung bình kW | Công suất đo sau chạy, không cộng thành toàn bộ HVAC |
| elevation_delta_m | D | U | Chênh Elevation hai đầu, m | Sau chạy, không suy ra độ dốc từng đoạn |
| weather_note, traffic_note | P | U | Ghi chú thời tiết hoặc rush hour/little traffic trong Overview | Mức chuyến, không thay lượng mưa hoặc tốc độ dòng xe |
| extra_load_note_kg | P | U | Chỉ lấy số trong ghi chú +…kg rõ ràng | Tải bổ sung được ghi, không phải tải toàn xe |
| payload_kg, occupants | U | U | Không có cân tải hay số người tin cậy | Không suy từ khối lượng xe |
| humidity_pct, rain_mm_h, wind_ms, slope_pct | U | U | Không có đo phù hợp | Không điền giả |
| road_type, gps | U | U | Không có phân loại theo cửa sổ được xác minh, không xuất tọa độ | Không suy loại đường từ tên vùng |

**Hợp đồng đầu vào.** Bản này không tạo ma trận huấn luyện. Chỉ family và thông số cấu hình là ngữ cảnh có thể biết trước. Phải thu thập riêng vận tốc dự kiến và dự báo thời tiết có mốc phát hành trước giờ đi nếu đánh giá dự báo trước chuyến. Không đưa ID, số đo sau chạy, điện áp, dòng điện, SoC cuối hay các cột dựng nhãn vào đầu vào.

## Tập khóa trước huấn luyện

Sắp chín ID RWTH theo 16 ký tự hex đầu SHA-256 của mã xe nguồn. Đánh số từ 1. Vị trí lẻ vào train, chia 4 dư 2 vào calibration, chia hết cho 4 vào final. Tất cả cửa sổ của một chuyến và mọi chuyến của một xe ở đúng một tập. BMW là external cho một phương pháp chỉ học RWTH. BMW đã được dùng trong mô hình cũ nên không độc lập đối với mô hình cũ.

Chỉ dùng train để chọn đặc trưng và siêu tham số, có thể kiểm tra chéo theo xe trong train. Dành calibration để xác định mức dự phòng sau khi khóa phương pháp. Chỉ đánh giá cuối trên final. Không điều chỉnh theo kết quả final. Mã SHA-256 khóa CSV chuẩn, danh sách chuyến và nội dung từng tập trong split.json. Đổi nguồn hoặc quy tắc đòi hỏi một phiên bản dữ liệu mới.

**Điểm yếu còn lại.** Toàn bộ bảy đoạn nóng và nhanh mới đến từ một Peugeot iOn trong train. Calibration và final đều không có trường hợp tương ứng. Mỗi tập này chỉ có hai xe. Tăng từ 29 lên 36 đoạn không đủ để kết luận khả năng tổng quát hóa ở khí hậu nóng. Không có dữ liệu mới ở ≥100 km/h và ≥30 °C. Không có phép đo thực địa VinFast.

## Chạy lại

Từ thư mục gốc với Python 3.14, `check` chỉ cần thư viện chuẩn, CSV gốc và tệp V2 trong Git. Lệnh này giải nén vào bộ nhớ, kiểm mã khóa, tính lại phân tập, thống kê và so báo cáo. Các số đếm cấp raw trong chế độ này được đọc từ báo cáo. Dùng `build` để kiểm lại từ ZIP.

```powershell
python -B -m scripts.energy_v2 check
python -B -m scripts.energy_v2 profiles
```

Tạo môi trường riêng khi cần đọc Parquet. Đặt cache và tệp tạm trong dự án. Có thể dùng môi trường đang có nếu đã cài các gói này.

```powershell
New-Item -ItemType Directory -Force .local/ml/v2/tmp | Out-Null
$env:TEMP = (Resolve-Path .local/ml/v2/tmp).Path
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = "$PWD/.local/ml/v2/pip-cache"
python -m venv .local/ml/v2/venv
$py = ".local/ml/v2/venv/Scripts/python.exe"
& $py -m pip install -r scripts/energy_v2/requirements.txt
& $py -B -m scripts.energy_v2.sources bmw rwth
& $py -B -m scripts.energy_v2 build
& $py -B -m unittest discover -s tests -p "test_energy_v2*.py" -v
```

Nếu thiếu ZIP, chạy bước tải sau trước khi kiểm cache. Hai nguồn được kiểm riêng. Nếu RWTH trả trang JavaScript, dùng Chrome đã cài và Playwright. Cũng có thể tải tệp công khai bằng trình duyệt rồi đặt đúng tên trong cache. Không cần tải lại khi cache đã khớp.

```powershell
& $py -B -m scripts.energy_v2.sources bmw --online
& $py -m pip install playwright==1.66.1
& $py -B -m scripts.energy_v2.sources rwth --online --browser
```

- BMW đọc `.local/ml/bmw.zip`. RWTH đọc `.local/ml/v2/Electric_Vehicle_and_Battery_Data.zip`. Mặc định không truy cập mạng. Dữ liệu tải tạm chỉ được thay vào cache sau kiểm kích thước, hash và CRC. Cache BMW có sẵn không bị ghi đè.
- Tùy chọn sau khi RDR mở lại, chạy `python -B -m scripts.energy_v2.sources ku --online`. Không dùng tùy chọn này trong kiểm tra V2. File tải thêm không thay đổi bản khóa.
- `build` dựng lại toàn bộ ở bộ nhớ rồi đối chiếu với bản đã phát hành. Nếu chưa có thư mục V2, chỉ tạo mới khi SHA-256 CSV trùng mã khóa. So byte CSV được giải nén để tránh khác biệt thư viện gzip. `profiles` tạo riêng `.local/ml/v2/profiles.jsonl`. Không ghép qua khoảng trống. Không đưa file này vào Git.
- `quality.json` lưu số liệu từ đầu vào đến đầu ra. `missing_field_samples` đếm tín hiệu khuyết trên toàn bộ hàng đo. `missing_count` và `missing_fraction` tính trên các cửa sổ đạt chuẩn. Số lần loại chuyến và loại cửa sổ có mẫu số khác nhau, không cộng hai loại.

### Đối chiếu lại MAE gốc

Trong môi trường cài `requirements-energy.txt`, chạy đoạn sau từ gốc dự án. Bốn fold dùng chính hàm fit và features cũ, chỉ tạo đối tượng tạm trong bộ nhớ. Không ghi mô hình hoặc thay thế metrics.

```python
import json
from scripts.train_highway import DATA, LeaveOneGroupOut, features, fit, np, read

rows = read("windows.csv", json.loads((DATA / "manifest.json").read_bytes()))
trip = np.array([r["trip"] for r in rows])
v, t, y = np.array([[float(r[k]) for k in ("kmh", "temp_c", "kwh_100km")] for r in rows]).T
x = np.array([features(s, c) for s, c in zip(v, t)])
errors = []
for train, test in LeaveOneGroupOut().split(x, y, trip):
    subset = test[(v[test] >= 100) & (t[test] > 25)]
    if len(subset):
        pred = fit(x[train], y[train]).predict(x[subset])
        errors.extend(abs(pred - y[subset]))
print(len(errors), np.mean(errors))
```

## Biên bản kiểm tra cục bộ

Chạy trên Windows, Python 3.14, từ mã gốc `94fc470` trên nhánh `feature/energy-data-v2`. Các bước đã tách thành commit tải và xác minh `d501b6c`, tích phân `f11fb83`, đọc hai nguồn `fe5df0c` và bản khóa kèm tài liệu này. Dịch vụ thử PostgreSQL và Redis chỉ lắng nghe loopback. Bộ test đầy đủ dùng TEST_DATABASE_URL và TEST_REDIS_URL trỏ đến hai dịch vụ. Không đưa thông tin kết nối vào Git.

| Lệnh | Kết quả |
|---|---|
| `python -B -m scripts.energy_v2 build` chạy lại khi đã có snapshot | Khớp CSV chuẩn, split và cả hai báo cáo từ cache |
| `python -B -m scripts.energy_v2 check` | SHA-256 CSV `29b226e4f6578492827997a17585068677fae35af739ddd6135ab951f1be8de4` |
| `python -B -m unittest discover -s tests -p "test_energy_v2*.py" -v` | 15/15 |
| `python -B -m unittest discover -s tests -v` | 155/155 |
| `python -B -m pytest -q -p no:cacheprovider` | 155/155 với hai dịch vụ, 272 cảnh báo. Lần không kết nối dịch vụ qua 149 và bỏ qua 6 |
| `python -B scripts/train_highway.py --check` | Mã 0, khớp bản gốc |
| `python -B scripts/calibrate_risk.py --check` | Mã 0, 1.830 cặp, P80 đạt 49/61 và P95 đạt 58/61 |
| `python -B eval/highway_gate.py` | 1.200 trường hợp, 1.097 lập được, 103 bị chặn, 0 sai khác |
| `python -B eval/risk_gate.py --check` | 6/6, 14.400 trường hợp chiến lược, 0 lỗi |
| `python -B eval/quality_gate.py --json .local/ml/v2/gate.json` | 14/14, 96/96 kịch bản, 0/126 phương án vi phạm |
