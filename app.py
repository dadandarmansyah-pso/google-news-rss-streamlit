# app.py
# ============================================================
# Garut News by Danz
# Mengambil metadata berita berdasarkan kata kunci:
# - Judul
# - Nama media
# - Tanggal publikasi
# - Link
#
# Aplikasi ini tidak mengambil atau menyimpan isi lengkap artikel.
# ============================================================

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import feedparser
import pandas as pd
import requests
import streamlit as st


# ============================================================
# KONFIGURASI APLIKASI
# ============================================================

st.set_page_config(
    page_title="Garut News By Danz",
    page_icon="📰",
    layout="wide",
)

GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"
WIB = ZoneInfo("Asia/Jakarta")

# Batas maksimum yang diterapkan aplikasi.
MAX_RESULTS_LIMIT = 100

# Timeout koneksi ke Google News dalam detik.
REQUEST_TIMEOUT = 15


# ============================================================
# PILIHAN BAHASA DAN REGION
# ============================================================

LANGUAGE_OPTIONS = {
    "Indonesia": {
        "hl": "id",
        "gl": "ID",
        "ceid": "ID:id",
    },
    "English - United States": {
        "hl": "en-US",
        "gl": "US",
        "ceid": "US:en",
    },
    "English - United Kingdom": {
        "hl": "en-GB",
        "gl": "GB",
        "ceid": "GB:en",
    },
    "Bahasa Melayu - Malaysia": {
        "hl": "ms",
        "gl": "MY",
        "ceid": "MY:ms",
    },
    "Japanese - Japan": {
        "hl": "ja",
        "gl": "JP",
        "ceid": "JP:ja",
    },
}

TIME_RANGE_OPTIONS = {
    "1 jam terakhir": {
        "query_value": "1h",
        "duration": timedelta(hours=1),
    },
    "24 jam terakhir": {
        "query_value": "1d",
        "duration": timedelta(days=1),
    },
    "7 hari terakhir": {
        "query_value": "7d",
        "duration": timedelta(days=7),
    },
    "30 hari terakhir": {
        "query_value": "30d",
        "duration": timedelta(days=30),
    },
}


# ============================================================
# FUNGSI BANTU
# ============================================================

def clean_text(value):
    """
    Membersihkan teks sederhana dari data RSS.

    Parameter:
        value: Nilai yang akan dibersihkan.

    Return:
        Teks yang sudah dibersihkan.
    """
    if value is None:
        return ""

    return " ".join(str(value).strip().split())


def build_google_news_rss_url(keyword, language_label, time_range_label):
    """
    Menyusun URL Google News RSS berdasarkan:
    - kata kunci;
    - bahasa dan region;
    - rentang waktu.

    Parameter:
        keyword: Kata kunci pencarian.
        language_label: Label bahasa yang dipilih pengguna.
        time_range_label: Label rentang waktu yang dipilih pengguna.

    Return:
        URL Google News RSS.
    """
    language_config = LANGUAGE_OPTIONS[language_label]
    time_config = TIME_RANGE_OPTIONS[time_range_label]

    # Operator "when" digunakan untuk membatasi rentang waktu
    # pada sisi pencarian Google News.
    search_query = f"{keyword} when:{time_config['query_value']}"

    parameters = {
        "q": search_query,
        "hl": language_config["hl"],
        "gl": language_config["gl"],
        "ceid": language_config["ceid"],
    }

    return f"{GOOGLE_NEWS_RSS_URL}?{urlencode(parameters)}"


def get_publisher(entry):
    """
    Mengambil nama media dari item RSS.

    Prioritas:
    1. Elemen source dari RSS.
    2. Bagian terakhir judul setelah pemisah ' - '.
    3. Nilai default jika tidak ditemukan.

    Parameter:
        entry: Satu item hasil parsing RSS.

    Return:
        Nama media/penerbit.
    """
    source = entry.get("source")

    if source:
        if isinstance(source, dict):
            publisher = clean_text(source.get("title", ""))

            if publisher:
                return publisher
        else:
            publisher = clean_text(source)

            if publisher:
                return publisher

    title = clean_text(entry.get("title", ""))

    if " - " in title:
        possible_publisher = title.rsplit(" - ", 1)[-1].strip()

        if possible_publisher:
            return possible_publisher

    return "Media tidak diketahui"


def get_clean_title(entry, publisher):
    """
    Mengambil judul berita dan menghapus nama media di bagian akhir
    jika nama media tersebut juga sudah tersedia pada kolom terpisah.

    Contoh:
        "Judul Berita - Nama Media"
    menjadi:
        "Judul Berita"

    Parameter:
        entry: Satu item hasil parsing RSS.
        publisher: Nama media yang telah ditemukan.

    Return:
        Judul yang sudah dibersihkan.
    """
    title = clean_text(entry.get("title", ""))

    if not title:
        return "Tanpa judul"

    publisher_suffix = f" - {publisher}"

    if (
        publisher != "Media tidak diketahui"
        and title.lower().endswith(publisher_suffix.lower())
    ):
        title = title[: -len(publisher_suffix)].strip()

    return title or "Tanpa judul"


def get_published_datetime(entry):
    """
    Mengubah tanggal publikasi RSS menjadi datetime UTC.

    feedparser biasanya menyediakan published_parsed atau updated_parsed.

    Parameter:
        entry: Satu item hasil parsing RSS.

    Return:
        Objek datetime UTC, atau None jika tanggal tidak tersedia.
    """
    time_struct = entry.get("published_parsed")

    if time_struct is None:
        time_struct = entry.get("updated_parsed")

    if time_struct is None:
        return None

    try:
        return datetime(
            year=time_struct.tm_year,
            month=time_struct.tm_mon,
            day=time_struct.tm_mday,
            hour=time_struct.tm_hour,
            minute=time_struct.tm_min,
            second=time_struct.tm_sec,
            tzinfo=timezone.utc,
        )
    except (TypeError, ValueError, AttributeError):
        return None


def format_published_date(published_at):
    """
    Mengubah datetime menjadi format tanggal dan waktu WIB.

    Parameter:
        published_at: Objek datetime dengan timezone.

    Return:
        Tanggal dalam format DD-MM-YYYY HH:MM WIB.
    """
    if published_at is None:
        return "Tanggal tidak tersedia"

    published_wib = published_at.astimezone(WIB)
    return published_wib.strftime("%d-%m-%Y %H:%M WIB")


@st.cache_data(
    ttl=900,
    show_spinner=False,
)
def fetch_google_news(
    keyword,
    language_label,
    time_range_label,
    max_results,
):
    """
    Mengambil dan memproses Google News RSS.

    Cache berlaku selama 900 detik atau 15 menit untuk mengurangi
    permintaan berulang ke Google News.

    Parameter:
        keyword: Kata kunci pencarian.
        language_label: Bahasa dan region.
        time_range_label: Rentang waktu.
        max_results: Jumlah maksimum hasil.

    Return:
        Tuple:
        - DataFrame hasil berita;
        - URL RSS yang digunakan;
        - jumlah item yang tanggalnya tidak dapat dibaca.
    """
    rss_url = build_google_news_rss_url(
        keyword=keyword,
        language_label=language_label,
        time_range_label=time_range_label,
    )

    headers = {
        "User-Agent": (
            "GoogleNewsRSSLearningApp/1.0 "
            "(educational, non-commercial Streamlit application)"
        ),
        "Accept": (
            "application/rss+xml, application/xml, text/xml; "
            "q=0.9, */*; q=0.8"
        ),
    }

    try:
        response = requests.get(
            rss_url,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )

        # Penanganan khusus jika terlalu banyak permintaan.
        if response.status_code == 429:
            raise RuntimeError(
                "Google News membatasi permintaan karena terlalu sering. "
                "Tunggu beberapa menit, lalu coba kembali."
            )

        response.raise_for_status()

    except requests.exceptions.Timeout as error:
        raise RuntimeError(
            "Permintaan ke Google News melewati batas waktu. "
            "Periksa koneksi internet dan coba kembali."
        ) from error

    except requests.exceptions.ConnectionError as error:
        raise RuntimeError(
            "Tidak dapat terhubung ke Google News. "
            "Periksa koneksi internet Anda."
        ) from error

    except requests.exceptions.HTTPError as error:
        status_code = (
            error.response.status_code
            if error.response is not None
            else "tidak diketahui"
        )

        raise RuntimeError(
            f"Google News memberikan respons HTTP {status_code}."
        ) from error

    except requests.exceptions.RequestException as error:
        raise RuntimeError(
            f"Gagal mengambil data RSS: {error}"
        ) from error

    feed = feedparser.parse(response.content)

    # bozo bernilai True jika feedparser menemukan struktur RSS/XML
    # yang tidak sepenuhnya valid. Feed tetap dapat memiliki data.
    if feed.bozo and not feed.entries:
        feed_error = clean_text(getattr(feed, "bozo_exception", ""))

        raise RuntimeError(
            "RSS Google News tidak dapat dibaca."
            + (f" Detail: {feed_error}" if feed_error else "")
        )

    if not feed.entries:
        empty_dataframe = pd.DataFrame(
            columns=[
                "Judul",
                "Media",
                "Tanggal",
                "Link",
                "_published_at",
            ]
        )

        return empty_dataframe, rss_url, 0

    now_utc = datetime.now(timezone.utc)
    selected_duration = TIME_RANGE_OPTIONS[time_range_label]["duration"]
    cutoff_time = now_utc - selected_duration

    news_rows = []
    unreadable_date_count = 0

    for entry in feed.entries:
        publisher = get_publisher(entry)
        title = get_clean_title(entry, publisher)
        link = clean_text(entry.get("link", ""))
        published_at = get_published_datetime(entry)

        # Abaikan item tanpa tautan.
        if not link:
            continue

        # Jika tanggal tersedia, terapkan filter waktu kedua di Python.
        # Toleransi 5 menit diberikan untuk kemungkinan perbedaan waktu
        # antara server dan waktu lokal.
        if published_at is not None:
            if published_at < cutoff_time - timedelta(minutes=5):
                continue
        else:
            unreadable_date_count += 1

        news_rows.append(
            {
                "Judul": title,
                "Media": publisher,
                "Tanggal": format_published_date(published_at),
                "Link": link,
                "_published_at": published_at,
            }
        )

    if not news_rows:
        empty_dataframe = pd.DataFrame(
            columns=[
                "Judul",
                "Media",
                "Tanggal",
                "Link",
                "_published_at",
            ]
        )

        return empty_dataframe, rss_url, unreadable_date_count

    dataframe = pd.DataFrame(news_rows)

    # Menghapus duplikat berdasarkan link.
    dataframe = dataframe.drop_duplicates(
        subset=["Link"],
        keep="first",
    )

    # Menghapus duplikat tambahan berdasarkan kombinasi judul dan media.
    dataframe["_duplicate_title"] = (
        dataframe["Judul"].str.lower().str.strip()
        + "|"
        + dataframe["Media"].str.lower().str.strip()
    )

    dataframe = dataframe.drop_duplicates(
        subset=["_duplicate_title"],
        keep="first",
    )

    dataframe = dataframe.drop(columns=["_duplicate_title"])

    # Mengurutkan berita terbaru terlebih dahulu.
    # Item tanpa tanggal ditempatkan di bagian bawah.
    dataframe = dataframe.sort_values(
        by="_published_at",
        ascending=False,
        na_position="last",
    )

    # Membatasi jumlah hasil.
    dataframe = dataframe.head(max_results).reset_index(drop=True)

    return dataframe, rss_url, unreadable_date_count


def validate_keyword(keyword):
    """
    Memvalidasi kata kunci pengguna.

    Return:
        Tuple:
        - status valid;
        - pesan validasi.
    """
    cleaned_keyword = clean_text(keyword)

    if not cleaned_keyword:
        return False, "Kata kunci belum diisi."

    if len(cleaned_keyword) < 2:
        return False, "Kata kunci minimal terdiri atas 2 karakter."

    if len(cleaned_keyword) > 200:
        return False, "Kata kunci maksimal terdiri atas 200 karakter."

    return True, ""


# ============================================================
# TAMPILAN APLIKASI
# ============================================================

st.title("📰 Google News RSS Reader")

st.write(
    "Cari berita berdasarkan kata kunci dan tampilkan metadata "
    "berupa judul, nama media, tanggal publikasi, dan tautan."
)

st.info(
    "Aplikasi ini hanya membaca metadata dari Google News RSS. "
    "Aplikasi tidak mengambil atau menyimpan isi lengkap artikel."
)


# ============================================================
# FORM PENCARIAN
# ============================================================

with st.form("news_search_form"):
    keyword_input = st.text_input(
        label="Kata kunci",
        placeholder="Contoh: energi terbarukan Indonesia",
        max_chars=200,
        help=(
            "Masukkan topik yang ingin dicari. "
            "Anda juga dapat menggunakan tanda kutip untuk frasa tepat, "
            'contoh: "sistem tenaga listrik".'
        ),
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        selected_language = st.selectbox(
            label="Bahasa dan region",
            options=list(LANGUAGE_OPTIONS.keys()),
            index=0,
        )

    with col2:
        selected_time_range = st.selectbox(
            label="Rentang waktu",
            options=list(TIME_RANGE_OPTIONS.keys()),
            index=2,
        )

    with col3:
        selected_max_results = st.number_input(
            label="Jumlah maksimum berita",
            min_value=5,
            max_value=MAX_RESULTS_LIMIT,
            value=50,
            step=5,
            help="Jumlah hasil dibatasi maksimal 100 berita.",
        )

    search_button = st.form_submit_button(
        label="Cari berita",
        type="primary",
        use_container_width=True,
    )


# ============================================================
# PROSES DAN HASIL PENCARIAN
# ============================================================

if search_button:
    keyword = clean_text(keyword_input)
    is_valid, validation_message = validate_keyword(keyword)

    if not is_valid:
        st.warning(validation_message)

    else:
        with st.spinner("Mengambil berita dari Google News RSS..."):
            try:
                result_dataframe, rss_url, unreadable_date_count = (
                    fetch_google_news(
                        keyword=keyword,
                        language_label=selected_language,
                        time_range_label=selected_time_range,
                        max_results=int(selected_max_results),
                    )
                )

            except RuntimeError as error:
                st.error(str(error))

            except Exception as error:
                st.error(
                    "Terjadi kesalahan yang tidak terduga saat memproses "
                    f"data: {error}"
                )

            else:
                if result_dataframe.empty:
                    st.warning(
                        "Tidak ditemukan berita yang sesuai dengan kata kunci "
                        f"“{keyword}” untuk rentang waktu yang dipilih."
                    )

                    st.caption(
                        "Coba gunakan kata kunci yang lebih umum atau pilih "
                        "rentang waktu yang lebih panjang."
                    )

                else:
                    st.success(
                        f"Ditemukan {len(result_dataframe)} berita untuk "
                        f"kata kunci “{keyword}”."
                    )

                    if unreadable_date_count > 0:
                        st.warning(
                            f"Terdapat {unreadable_date_count} item RSS "
                            "yang tanggal publikasinya tidak dapat dibaca. "
                            "Item tersebut tetap ditampilkan jika memenuhi "
                            "persyaratan lainnya."
                        )

                    # Menambahkan nomor urut.
                    display_dataframe = result_dataframe.copy()
                    display_dataframe.insert(
                        0,
                        "No.",
                        range(1, len(display_dataframe) + 1),
                    )

                    # Kolom internal tidak ditampilkan.
                    display_dataframe = display_dataframe.drop(
                        columns=["_published_at"],
                        errors="ignore",
                    )

                    # Urutan kolom tabel.
                    display_dataframe = display_dataframe[
                        [
                            "No.",
                            "Judul",
                            "Media",
                            "Tanggal",
                            "Link",
                        ]
                    ]

                    st.subheader("Hasil pencarian")

                    st.dataframe(
                        display_dataframe,
                        use_container_width=True,
                        hide_index=True,
                        column_config={
                            "No.": st.column_config.NumberColumn(
                                "No.",
                                width="small",
                                format="%d",
                            ),
                            "Judul": st.column_config.TextColumn(
                                "Judul",
                                width="large",
                            ),
                            "Media": st.column_config.TextColumn(
                                "Media",
                                width="medium",
                            ),
                            "Tanggal": st.column_config.TextColumn(
                                "Tanggal",
                                width="medium",
                            ),
                            "Link": st.column_config.LinkColumn(
                                "Link",
                                display_text="Buka berita",
                                width="medium",
                            ),
                        },
                    )

                    # Menyiapkan file CSV yang dapat diunduh.
                    csv_data = display_dataframe.to_csv(
                        index=False,
                    ).encode("utf-8-sig")

                    file_timestamp = datetime.now(WIB).strftime(
                        "%Y%m%d_%H%M%S"
                    )

                    st.download_button(
                        label="Unduh hasil sebagai CSV",
                        data=csv_data,
                        file_name=(
                            f"google_news_{file_timestamp}.csv"
                        ),
                        mime="text/csv",
                        use_container_width=True,
                    )

                    with st.expander("Informasi teknis pencarian"):
                        st.write(f"**Kata kunci:** {keyword}")
                        st.write(
                            f"**Bahasa/region:** {selected_language}"
                        )
                        st.write(
                            f"**Rentang waktu:** {selected_time_range}"
                        )
                        st.write(
                            f"**Jumlah hasil:** "
                            f"{len(display_dataframe)}"
                        )
                        st.write(
                            "**Cache aplikasi:** 15 menit untuk kombinasi "
                            "pencarian yang sama"
                        )
                        st.code(rss_url, language="text")


# ============================================================
# FOOTER
# ============================================================

st.divider()

st.caption(
    "Aplikasi pembelajaran berbasis Google News RSS. "
    "Hak atas judul dan artikel dimiliki oleh masing-masing penerbit. "
    "Aplikasi ini hanya menampilkan metadata serta tautan menuju sumber "
    "dan tidak menyimpan isi lengkap artikel."
)