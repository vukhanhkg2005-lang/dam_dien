"""Authoring sources for the synthetic benchmark. Gold labels never call the assistant."""
from hashlib import sha256
import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/eval/phase6"
PLACES = (("ct_mytho","Mỹ Tho"),("vt_baria","Bà Rịa"),("hoian","Hội An"),
          ("thuduc","Thủ Đức"),("bacmyan","Bắc Mỹ An"),("ct_cantho","Cần Thơ"),
          ("longkhanh","Long Khánh"),("end","Phan Thiết"),("ct_vinhlong","Vĩnh Long"),
          ("vt_vungtau","Vũng Tàu"))
CARS = (3, 5, 6, 7, 8, 9)
LEVELS = (0, 9.5, 10, 22, 31.5, 49, 60.5, 72, 88.5, 100)
# One line is one independently labelled semantic frame. The prefix on incidents is gold.
FRAMES = {
"energy": """Pin {car} còn {level}, đến {place} nổi không?
Tới {place} pin {car} sẽ còn bao nhiêu?
Mình đi {car} pin {level}, đủ dự phòng đến đích chứ?
{car} hiện {level} pin, liệu về tới {place} được chứ
Dự báo pin thấp nhất của {car} khi qua {place} là mấy phần trăm?
Từ mức pin {level} xe {car} có thể chạy thêm mấy cây?
Dưới trời mưa {car} còn đủ pin tới {place} chứ?
{car} đang SOC {soc}, ước tính pin khi đến {place}
Xe {car} còn {level} pin đã tính đến dự phòng chưa
Đi qua {place}, {car} hao điện ra sao?
{car} vượt dốc đến {place} cần bao nhiêu pin?
Tính giúp tầm đi của {car} khi còn {level} pin
{car} xuống {level} pin thì quãng đường còn chạy được là bao nhiêu?
Dự kiến {car} chạm {place} sẽ còn lại mấy phần trăm điện?
Kiểm tra SOC của {car} lúc đến {place} giúp với
Liệu {car} có dư pin khi đi qua {place} lúc mưa lớn?
Pin lúc tới đích của {car} có thấp hơn lúc tới {place}?
{car} trên cao tốc tiêu hao điện cỡ nào với {level} pin
Xe {car} có đủ điện đến {place} khi xuất phát ở {level} không
Pin {level} trên {car}, đến nơi còn trên ngưỡng dự phòng chứ""",
"route": """Trạm sạc kế tiếp cho {car} trên đường đi {place} là đâu?
Chạy {car} đến {place} thì dừng ở đâu?
Cả tuyến đến {place} của {car} có bao nhiêu lần dừng?
Từ đây chạy {car} đến {place} còn mấy giờ?
Lộ trình {car} qua {place} còn xa lắm không
{car} đi hướng {place}, tìm trụ tiếp theo cho mình
traffic|Nếu kẹt xe trên đường tới {place} thì {car} đổi tuyến sao?
offline|Trạm ở {place} đang hỏng, {car} chuyển qua đâu?
full|Trụ ở {place} kín chỗ rồi, {car} đi đâu tiếp?
outage|Mất kết nối trạm ở {place}, {car} đi đường nào?
drain|Pin {car} tụt nhanh, còn {level}, đổi trạm ở {place} nhé?
Đoạn đường còn lại tới {place} của {car} bao nhiêu km?
Tìm điểm sạc khác gần {place} cho {car}
Tới {place} mất bao lâu nếu đi {car} vậy?
{car} ghé {place} xong thì tới trạm nào?
{car} có cần đổi tuyến khi đi qua {place}?
traffic|Ùn tắc gần {place}, có phương án nào cho {car}?
offline|Trụ sạc {place} ngừng hoạt động thì {car} đổi sang đâu?
full|Trạm {place} hết chỗ, còn trạm nào khác cho {car}?
outage|Không lấy được trạng thái trụ ở {place}, {car} đi tiếp thế nào""",
"charge": """{car} cắm sạc ở {place} bao lâu thì xong?
Tại {place} xe {car} cần sạc bao nhiêu phút?
{car} xếp hàng chờ trụ ở {place} lâu không?
Lịch sạc {car} ở {place} hết mấy phút
Đến {place} pin còn {level} thì {car} sạc mất bao lâu?
{car} tới {place} khi nào rút cáp được?
Cho biết thời gian sạc của {car} ở {place}
Nạp điện cho {car} tại {place} đến mấy giờ thì xong
{car} phải cắm điện ở {place} bao lâu nhỉ
{car} tại {place} sạc xong lúc nào?
Thời gian chờ sạc của {car} tại {place} tính thế nào
{car} sạc ở {place} mất bao nhiêu phút nếu đang {level}?
Sạc nhanh tại {place} cho {car} mất mấy phút
Sạc đầy {car} tại {place} tốn bao lâu
Nếu {car} nạp pin ở {place} thì chờ bao lâu?
Bao lâu nữa mới rút sạc {car} tại {place}?
Sạc {car} đến {level} ở {place} có lâu không?
Tổng thời gian nạp điện của {car} khi dừng tại {place}
Có phải chờ trụ để sạc {car} ở {place} không
Dừng sạc tại {place} với {car} thì tính cả xếp hàng mất mấy phút""",
"amenity": """Chờ sạc {car} ở {place} có quán ăn nào gần?
Tìm quán cà phê gần trạm {place} khi sạc {car}
Đang sạc {car} ở {place}, đi bộ đi đâu kịp?
Sạc {car} tại {place} tranh thủ ăn trưa ở đâu?
Chỗ nghỉ chân cho nhà mình lúc sạc {car} ở {place}
{car} chờ nạp điện gần {place}, có điểm vui chơi nào không?
Có chỗ uống nước quanh trạm {place} cho tài xế {car}?
{car} dừng tại {place} thì ghé đâu giải lao?
Gần trạm {place} có gì ăn tối lúc đợi {car} nạp điện
Vừa cắm sạc {car} ở {place}, đi dạo được mấy phút
Sạc {car} 35 phút ở {place} kịp ăn gì?
Cắm điện {car} gần {place}, có chỗ ăn cho bé không?
{car} sạc tại {place}, ghé cafe rồi quay lại xe kịp không?
Trong lúc sạc {car} ở {place} có thể nghỉ ngơi chỗ nào
Tiện ích quanh trạm {place} trong lúc chờ {car} sạc
{car} dừng sạc tại {place}, ghé công viên gần đó được không
Mình cần tìm nhà hàng lúc sạc {car} ở {place}
Ở {place} chờ {car} sạc thì ăn uống chỗ nào ổn?
Quanh trạm sạc {place} có gì làm khi chờ xe {car}?
Gợi ý điểm tham quan gần nơi sạc {car} tại {place}""",
"weather": """Đi {car} qua {place}, dự báo thời tiết thế nào?
Thời tiết mô phỏng cho {car} ở {place} đang là gì?
{car} đến {place} gặp mưa thì điều kiện thay đổi ra sao?
Lúc {car} qua {place} trời khô hay mưa?
{car} tới {place} lúc trời mưa đã tính hệ số chưa?
Với {car}, {place} đang áp dụng thời tiết nào
Ảnh hưởng của mưa ở {place} lên xe {car} có được tính?
Nhiệt độ dự kiến ở {place} khi {car} tới là bao nhiêu?
{car} chạy qua {place} nếu trời đổ mưa thì sao?
Mưa lớn ở {place} ảnh hưởng thế nào tới {car}?
{car} gặp mưa rào tại {place} thì mô hình giả định gì?
{car} đang ở {place}, nhiệt độ ngoài trời hiện bao nhiêu?
Khi {car} đi từ {place}, thời tiết mặc định khô ráo à?
Dự báo mưa trên đường {car} đến {place} thế nào
{car} đến {place} gặp gió mạnh thì sao?
Cấu hình thời tiết của {car} qua {place} có giả lập mưa không?
Điều kiện mưa gió cho {car} ở {place} đã tính chưa?
{car} qua {place}, trời có mưa không nhỉ
{car} chạy trong trời nắng ở {place} có được tính vào mô hình?
{car} đi qua {place} lúc trời lạnh thì giả định thế nào""",
"other": """Cho giá mua {car} ở {place}
Viết bài quảng cáo bán {car} tại {place}
Kể chuyện về {car} ở {place}
Chơi game trên {car} lúc ở {place} được chứ
Đặt phòng khách sạn ở {place} cho người chạy {car}
Xem bóng đá khi đi {car} qua {place} ở kênh nào?
Mở nhạc cho tài xế {car} trên đường đến {place}
Tìm việc làm tài xế {car} tại {place}
{car} biển số {place} đóng thuế bao nhiêu?
Tính lãi vay trả góp {car} tại {place}
Mua xe {car} ở {place} có khuyến mãi gì
Soạn email giới thiệu {car} tại {place}
Đánh giá phim quay về {car} và {place}
Xin công thức nấu món đặc sản {place} mang lên {car}
Cổ phiếu công ty làm {car} ở {place} bao nhiêu
Tìm laptop để dùng trong {car} tại {place}
Hướng dẫn đổi màu sơn {car} tại {place}
So giá bảo hiểm {car} ở {place}
{car} ở {place}
Xin số đại lý bán {car} ở {place}"""
}


def plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.replace("đ","d").replace("Đ","D"))
                   if not unicodedata.combining(c))


def generate():
    for label, group in FRAMES.items():
        for index, template in enumerate(group.splitlines()):
            incident, _, pattern = template.rpartition("|")
            for variant in range(10):
                place_id, place = PLACES[(index + variant) % len(PLACES)]
                car = CARS[(index + 5 * variant) % len(CARS)]
                value = LEVELS[(3 * index + variant) % len(LEVELS)]
                soc = str(value).replace(".", "," if variant % 3 else ".")
                text = pattern.format(car=("VF " if variant % 2 else "vf") + str(car), place=place,
                                      level=soc + (" phần trăm" if variant == 4 else "%"), soc=soc)
                if variant in (1, 6):
                    text = plain(text)
                target = dict(intent=label, vehicle_id=f"vf{car}", incident=incident or None,
                              place_id=place_id if "{place}" in pattern else None,
                              soc=value if "{level}" in pattern or "{soc}" in pattern else None)
                if label == "other":
                    target.update(vehicle_id=None, place_id=None)
                yield dict(id=f"{label}-{index+1:02}-{variant}", group=f"{label}-{index+1:02}",
                           task="extract", text=text, target=target)


def digest(raw):
    return sha256(raw).hexdigest()


def payload():
    return "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in generate()).encode()


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    raw = payload()
    with (DATA / "questions.jsonl").open("xb") as out:
        out.write(raw)
    print(digest(raw))
