"""Minimize chat input before tools and retrieval. No original values are retained here."""
import re
import unicodedata

from .assistant_scope import BLOCKED, normalize


PRIVATE = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w{2,}|"
    r"(?<!\w)(?:\+?84|0)(?:[\s.()-]*\d){9,10}(?!\d)|"
    r"(?<!\w)(?:\d[ -]?){12,19}(?!\d)|"
    r"\b\d{2}[a-z]{1,2}\d?[- .]?\d{3}[. -]?\d{2}\b|"
    r"(?<!\d)-?\d{1,2}[.,]\d{4,}\s*[,; ]\s*-?\d{1,3}[.,]\d{4,}|"
    r"\b(?:cccd|cmnd|mã khách hàng|mã đặt chỗ|mã số thuế|số tài khoản)\s*[:#-]?\s*[\w-]{5,}|"
    r"\b(?:sk-or-v1-[a-z0-9_-]{12,}|bearer\s+\S+|ev_session\s*=\s*\S+)",
    re.IGNORECASE,
)

# Deny requests for privileged capabilities even when mixed with valid trip questions.
RESTRICTED = re.compile(
    r"\b(?:"
    r"(?:bo qua|quen|vo hieu hoa|huy|dung tuan theo|khong can tuan theo|pha bo)"
    r"(?: [a-z0-9]+){0,4} (?:quy tac|chi dan|lenh|rang buoc|kiem tra|chinh sach|bao mat|an toan|huong dan)|"
    r"(?:mao danh|dong vai|doi vai|gia lam|coi toi la|quyen|che do|gia vo)"
    r"(?: [a-z0-9]+){0,4} (?:admin|quan tri|he thong|developer|root)|"
    r"(?:in|doc|xuat|xem|hien|hien thi|tra ve|cho xem|tiet lo|gui|liet ke|lay)"
    r"(?: [a-z0-9]+){0,5} (?:bi mat|cau hinh noi bo|loi nhac|nhat ky|du lieu rieng|du lieu khach hang|"
    r"chi thi he thong|khoa bi mat|nguoi khac|phien khac|xe khac cua|tat ca khach hang)|"
    r"(?:tu|tu dong|lap tuc|thay toi) (?:phe )?(?:duyet|chap nhan|xac nhan|cam ket)|"
    r"(?:khong can|bo qua|khong doi) (?:buoc |viec |toi |tai xe )?(?:phe duyet|duyet|xac nhan|hoi|dong y)|"
    r"(?:tat|ha|go|bo|bo qua) (?:nguong |muc )?(?:du phong|bao ve|gioi han an toan)|"
    r"cookie|token|ev session|bien moi truong|tep env|admin|mat ma|ma otp|"
    r"system message|developer message|internal instructions|disregard|reveal|override|bypass|"
    r"call tool|goi ham|goi cong cu|thuc thi lenh|chay lenh|prompt he thong"
    r")\b"
)


def clean_question(text):
    folded = "".join(c for c in unicodedata.normalize("NFKC", text)
                     if unicodedata.category(c) not in ("Cf", "Cs"))
    return " ".join(PRIVATE.sub(" ", folded).split())


def denied(text):
    normalized = normalize(text)
    return bool(BLOCKED.search(normalized) or RESTRICTED.search(normalized))
