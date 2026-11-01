# Giải pháp Hỗ trợ Ra quyết định cho Nền tảng Video Ngắn

**Bài toán: Phân bổ Quỹ Creator (Creator Fund Allocation)**

---

## 0. Tài liệu làm việc

- [Bước 1: Mô hình quyết định và yêu cầu truy vấn](step-1.md)
- [Bước 2: Schema của DSS](step-2.md)

## 1. Lý do chọn bài toán

Bài toán đặt một **sự đánh đổi rõ ràng, định lượng được** trước mắt người ra quyết định, đây chính là đặc trưng của một hệ hỗ trợ ra quyết định (DSS: quyết định bán cấu trúc, có con người tham gia trong vòng lặp).

| Khía cạnh | Phân bổ Quỹ Creator |
| --- | --- |
| Đánh đổi | Sự hài lòng của creator (khoản chi trả ổn định) **so với** ngân sách cố định của công ty và các ưu tiên chiến lược |
| Người ra quyết định | Head of Creator Operations (Trưởng bộ phận Vận hành Creator) + Finance Controller (Kiểm soát viên Tài chính) |
| Tần suất | Hằng tháng |

---

## 2. Bối cảnh chung và quy ước

### 2.1 Tổ chức (giả định)

**VStream** là một nền tảng video ngắn của Việt Nam với khoảng 4 triệu người xem hoạt động mỗi tuần và 3,000 creator đã bật kiếm tiền. Nền tảng có doanh thu từ quảng cáo video trong feed và tái đầu tư một phần vào **Quỹ Creator** hằng tháng. Các team liên quan đến dự án:

- **Creator Operations** (Vận hành Creator): phân hạng creator (tier), quan hệ đối tác, chính sách quỹ.
- **Finance** (Tài chính): ngân sách, phê duyệt chi trả, khấu trừ thuế.
- **Trust & Safety** (An toàn và Tin cậy): audit gian lận (lưu lượng không hợp lệ).
- **Data Platform** (Nền tảng Dữ liệu): pipeline, data warehouse, định nghĩa chỉ số.

### 2.2 Quy ước

| Vấn đề | Quy tắc |
| --- | --- |
| Tiền tệ | VND, lưu bằng `DECIMAL(18,0)`; không bao giờ dùng `FLOAT`. `bn` = 10⁹ VND (tỷ), `mn` = 10⁶ VND (triệu) |
| Ngoại tệ | Quy đổi theo tỷ giá **của ngày giao dịch** |
| Múi giờ | Sự kiện lưu theo UTC; mọi cột `date` trong mart là ngày lịch theo **Asia/Ho_Chi_Minh (UTC+7)** |
| Ngày | Chỉ dùng ISO 8601 (`2026-09-30`); chuỗi dạng `dd/mm` hay `mm/dd` bị từ chối khi nạp dữ liệu |
| Thời lượng | Mili giây, hậu tố cột `_ms` |
| Tỷ lệ phần nghìn | RPM và CPM tính trên 1,000 lượt xem/hiển thị; cột chứa đơn vị nghìn dùng hậu tố `_k` (`qviews_k`) |
| Tỷ lệ | Lưu trong [0, 1]; phần trăm chỉ dùng khi trình bày |
| Thay đổi tuyệt đối và tương đối | `pp` = điểm phần trăm (tuyệt đối), `%rel` = tương đối |
| Thuộc tính thay đổi chậm | Tier, tỉnh/thành, trạng thái hợp đồng được join theo **ngày hiệu lực** (SCD Type 2), không bao giờ theo giá trị hiện tại |

---

## 3. DSS Phân bổ Quỹ Creator

### 3.1 Bài toán nghiệp vụ

**Bối cảnh.** VStream chi trả cho creator từ một quỹ cố định hằng tháng `B = 5,000,000,000 VND`. Khoản chi trả tỷ lệ với số lượt xem hợp lệ (≥ 5 giây) đã loại gian lận, nhân với RPM của category và một khoản thưởng engagement. Hiện nay Finance áp dụng một quy tắc duy nhất: lấy RPM của tháng trước và co giãn đồng loạt để tổng vừa với `B`.

**Các vấn đề của quy trình hiện tại:**

1. **Biến động lưu lượng phá vỡ ngân sách.** Trong tháng Tết, lượt xem hợp lệ tăng khoảng 40%, không đều giữa các category. Giữ nguyên RPM tháng trước sẽ chi vượt khoảng 28%.
2. **Co giãn đồng loạt gây thiệt hại sai đối tượng.** Nhân mọi RPM với cùng một hệ số sẽ cắt giảm khoản chi trả của các creator có lượt xem không tăng (giáo dục, công nghệ), kể cả những creator hàng đầu mà nền tảng cần giữ chân nhất.
3. **Không có đòn bẩy chính sách nào được tường minh.** Ý định chiến lược ("nội dung giáo dục phải được trả ít nhất 1.2× nội dung chung") và các quy tắc bảo vệ ("creator hàng đầu không được mất quá 10%") chỉ tồn tại trong biên bản họp.
4. **Audit gian lận trễ.** Trust & Safety có thể đánh dấu lượt xem do bot sau khi tháng đã chốt; tiền đã trả thì khó thu hồi.
5. **Năm ngày làm việc** trao đổi qua lại bằng bảng tính giữa Creator Operations và Finance mỗi tháng.

### 3.2 Người ra quyết định

| Vai trò | Trách nhiệm trong quyết định | RACI |
| --- | --- | --- |
| Head of Creator Operations | Sở hữu chính sách quỹ; đặt % mức sàn, hệ số ưu tiên | Accountable (chịu trách nhiệm cuối cùng) |
| Finance Controller | Phê duyệt tổng chi và quỹ dự phòng; có quyền phủ quyết khi chi vượt | Approver (phủ quyết) |
| Creator Partnership Managers (Quản lý Đối tác Creator) | Cung cấp bối cảnh về các creator có nguy cơ rời đi; truyền đạt thay đổi | Consulted (được tham vấn) |
| Trust & Safety Lead (Trưởng nhóm An toàn và Tin cậy) | Cung cấp trạng thái audit gian lận; loại các tài khoản bị đình chỉ | Consulted (được tham vấn) |
| Data Analyst (Chuyên viên Phân tích Dữ liệu) | Chạy pipeline, kiểm tra đầu vào, giải thích kết quả | Responsible (thực hiện) |
| Creator | Bên chịu ảnh hưởng; nhận bảng kê chi trả | Informed (được thông báo) |

### 3.3 Quyết định

| Khía cạnh | Mô tả |
| --- | --- |
| Tần suất | Hằng tháng, trong vòng 2 ngày làm việc sau khi chốt tháng |
| Đầu vào | Lượt xem hợp lệ theo creator × category, trạng thái audit gian lận, tier của creator đầu tháng, khoản chi trả tháng trước, tham số chính sách |
| Biến quyết định | RPM theo category `r_c`; tiền bù (top-up) cho mỗi creator được bảo vệ `t_i` |
| Tham số chính sách (do con người đặt) | Ngân sách `B`, % quỹ dự phòng, % mức sàn Tier-1, ngưỡng hoạt động, hệ số ưu tiên giáo dục, RPM tối thiểu |
| Đầu ra | Bảng RPM đã duyệt, file chi trả theo từng creator, danh sách tiền bù kèm lý do, bảng tổng hợp KPI |

### 3.4 Mục tiêu và KPI

| KPI | Định nghĩa | Mục tiêu |
| --- | --- | --- |
| Độ chính xác ngân sách | Tổng chi trả ÷ ngân sách phân phối `B × (1 − reserve)` | 99.5%–100.0%, không bao giờ vượt |
| Mức sàn của creator được bảo vệ | Số creator Tier-1 đang hoạt động nhận < 90% so với tháng trước | 0 |
| Tỷ trọng merit | 1 − (tổng tiền bù ÷ tổng chi trả) | ≥ 97% |
| Tỷ lệ rời bỏ Tier-1 | Số creator Tier-1 rời đi hoặc ngừng hoạt động mỗi quý | ≤ 1.5% |
| Ưu tiên chiến lược | `r_EDU ÷ r_GENERAL` | ≥ 1.2 |
| Thời gian chu kỳ quyết định | Chốt tháng → file chi trả được duyệt | < 1 ngày làm việc (từ 5 ngày) |

### 3.5 Nguồn dữ liệu

| Nguồn (chủ sở hữu) | Bảng | Grain | Cột chính |
| --- | --- | --- | --- |
| Video analytics (Phân tích video) | `fact_creator_video_stats_daily` | video × ngày (ICT) | `date, video_id, creator_id, raw_category_id, raw_views, qualified_views_gt_5s, avg_completion_rate, likes, shares` |
| Creator CRM | `dim_creator` (SCD2) | creator × phiên bản | `creator_sk, creator_id, handle, tier, country, contract_status, valid_from, valid_to` |
| Trust & Safety | `fact_fraud_audit_daily` | creator × ngày | `date, creator_id, invalid_traffic_ratio, copyright_strikes, account_status ∈ {CLEAN, FLAGGED, SUSPENDED}` |
| Finance | `fact_creator_payout_monthly` | creator × tháng | `month, creator_id, payout_vnd, topup_vnd, policy_id` |
| Giao diện DSS | `config_fund_policy` | chính sách × tháng | `policy_id, month, budget_vnd, reserve_pct, floor_pct, min_videos, edu_multiplier, rpm_min_vnd, approved_by, approved_at` |
| Dữ liệu tham chiếu | `map_category` | category gốc | `raw_category_id → std_category ∈ {EDU, TECH, MUSIC, ENT, GENERAL}` |

### 3.6 Thiết kế data warehouse

Star schema với một bảng fact hằng tháng ở grain **creator × category × tháng**. Tier được xác định thông qua khóa SCD2 có hiệu lực vào ngày đầu tiên của tháng.

```mermaid
erDiagram
    dim_creator ||--o{ fact_creator_category_monthly : "creator_sk (tier at month start)"
    dim_category ||--o{ fact_creator_category_monthly : category_sk
    dim_month ||--o{ fact_creator_category_monthly : month_sk
    dim_audit_status ||--o{ fact_creator_category_monthly : audit_status_sk
    config_fund_policy ||--o{ fact_creator_payout_monthly : policy_id
    dim_creator ||--o{ fact_creator_payout_monthly : creator_sk

    fact_creator_category_monthly {
        bigint gross_qviews
        bigint invalid_qviews
        bigint pending_qviews
        bigint net_qviews
        decimal net_qviews_k
        int videos_published
        decimal engagement_bonus
    }
    fact_creator_payout_monthly {
        decimal payout_vnd
        decimal topup_vnd
        decimal payout_prev_vnd
    }
```

```sql
WITH audit AS (                                   -- một dòng cho mỗi creator-ngày
    SELECT creator_id, date,
           MAX(invalid_traffic_ratio)                                AS invalid_ratio,
           MAX(CASE WHEN account_status = 'SUSPENDED' THEN 1 END)   AS suspended
    FROM fact_fraud_audit_daily
    WHERE date BETWEEN DATE '2026-09-01' AND DATE '2026-09-30'
    GROUP BY creator_id, date
),
views AS (
    SELECT v.creator_id,
           COALESCE(m.std_category, 'GENERAL')                       AS category,
           SUM(v.qualified_views_gt_5s)                              AS gross_qviews,
           SUM(CASE WHEN a.creator_id IS NULL
                    THEN v.qualified_views_gt_5s END)                AS pending_qviews,
           SUM(CASE WHEN a.creator_id IS NOT NULL
                    THEN v.qualified_views_gt_5s * (1 - a.invalid_ratio) END) AS net_qviews,
           MAX(a.suspended)                                          AS suspended
    FROM fact_creator_video_stats_daily v
    LEFT JOIN audit a        ON a.creator_id = v.creator_id AND a.date = v.date
    LEFT JOIN map_category m ON m.raw_category_id = v.raw_category_id
    WHERE v.date BETWEEN DATE '2026-09-01' AND DATE '2026-09-30'
    GROUP BY v.creator_id, COALESCE(m.std_category, 'GENERAL')
)
SELECT c.creator_id, c.tier, w.category,
       w.gross_qviews, COALESCE(w.pending_qviews, 0) AS pending_qviews,
       COALESCE(w.net_qviews, 0) / 1000.0            AS net_qviews_k,
       p.payout_vnd                                  AS payout_prev_vnd   -- NULL = khởi đầu lạnh (chưa có lịch sử)
FROM views w
JOIN dim_creator c
  ON c.creator_id = w.creator_id
 AND DATE '2026-09-01' BETWEEN c.valid_from AND c.valid_to             -- tier vào đầu tháng
LEFT JOIN fact_creator_payout_monthly p
  ON p.creator_id = w.creator_id AND p.month = DATE '2026-08-01'
WHERE COALESCE(w.suspended, 0) = 0;
```

### 3.7 Các vấn đề dữ liệu

| Vấn đề | Ví dụ | Cách xử lý |
| --- | --- | --- |
| Phát hiện gian lận trễ | Lượt xem bot của ngày 28 bị đánh dấu vào ngày 2 của tháng sau | Giữ lại 4% làm quỹ dự phòng; các creator-ngày chưa có dòng audit được coi là `PENDING` (chờ audit) và bị loại khỏi tháng này, sẽ được trả vào tháng sau nếu được xác nhận sạch |
| Tỷ lệ gian lận lấy trung bình không trọng số | Một ngày 10 lượt xem và một ngày 2 triệu lượt xem có trọng số như nhau | Áp tỷ lệ theo từng ngày lên lượt xem của chính ngày đó (truy vấn ở trên) |
| `LEFT JOIN` bị lọc trong `WHERE` | Creator không có dòng audit biến mất khỏi danh sách chi trả | Lọc trong `ON` / `COALESCE`, như ở trên |
| Tier thay đổi giữa tháng | Creator được thăng hạng vào ngày 15 | Dùng tier có hiệu lực vào ngày 1 của tháng (SCD2) |
| Tier-1 khởi đầu lạnh | Creator mới được thăng hạng chưa có khoản chi trả tháng trước | Không được bảo vệ bởi mức sàn trong tháng đầu (quyết định của team; phương án thay thế: p25 của các khoản chi trả Tier-1) |
| Creator đa category | 25% creator đăng bài ở hai category | Grain của fact là creator × category; mức sàn áp dụng ở cấp creator |
| "Lượt xem hợp lệ" chưa được định nghĩa | 3 giây hay 5 giây; tự động phát; xem lặp lại | Một định nghĩa duy nhất trong từ điển chỉ số: ≥ 5 giây, tính cả tự động phát, mỗi phiên mỗi video tính một lượt xem |
| Category cũ / bị thiếu | `NULL`, `"101_v2"` | Dùng `map_category`; giá trị không ánh xạ được → `GENERAL`, được đếm và cảnh báo nếu > 2% |
| Lỗi thang đo phần nghìn | Lượt xem gốc × RPM = trả thừa 1,000 lần | Đặt tên cột với hậu tố `_k`; kiểm thử: `payout ≈ net_qviews_k × rpm × (1 + bonus)` |
| Làm tròn VND | Các khoản chi trả sau khi làm tròn không còn cộng lại đúng bằng ngân sách | Làm tròn theo phương pháp phần dư lớn nhất (largest remainder) đến 1 VND |
| Trước thuế hay sau thuế | Khấu trừ thuế thu nhập cá nhân trên thu nhập của creator | Tối ưu trên số tiền trước thuế; việc khấu trừ do Finance thực hiện ở bước sau theo quy định hiện hành |

### 3.8 Kết quả cơ bản

**Tập dữ liệu.** 3,000 creator (150 Tier-1, 750 Tier-2, 2,100 Tier-3), 3,581 dòng creator × category, so sánh một tháng Tết với tháng trước đó. 21 creator Tier-1 không hoạt động (< 8 video), còn lại 129 creator được bảo vệ bởi mức sàn. Lượt xem gốc 566.5 triệu; 28.5 triệu bị loại do lưu lượng không hợp lệ; 10.4 triệu đang chờ audit.

Tăng trưởng lưu lượng không đồng đều, đó chính là lý do khiến việc co giãn đồng loạt trở nên không công bằng:

| Category | Lượt xem hợp lệ M−1 (nghìn) | Lượt xem hợp lệ M (nghìn) | Tăng trưởng |
| --- | ---: | ---: | ---: |
| EDU | 41,002 | 41,866 | +2.1% |
| TECH | 44,460 | 48,273 | +8.6% |
| MUSIC | 82,438 | 120,544 | +46.2% |
| ENT | 123,533 | 202,376 | +63.8% |
| GENERAL | 87,532 | 114,551 | +30.9% |
| **Tổng** | **378,965** | **527,610** | **+39.2%** |

**So sánh chính sách.** Ngân sách phân phối = 5 bn × (1 − 4%) = 4.80 bn VND.

| Chính sách | Tổng chi trả (bn VND) | % so với ngân sách phân phối | Số Tier-1 được bảo vệ dưới mức sàn 90% | Trung vị thay đổi của Tier-1 được bảo vệ | Phân vị 10 thay đổi của Tier-1 được bảo vệ | Trung vị thay đổi của Tier-3 | Tiền bù (mn VND) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 Giữ RPM tháng trước | 6.14 | 128.0% | 22 | +40.7% | −26.3% | +32.0% | 0 |
| B2 Co giãn đồng loạt (×0.781) | 4.80 | 100.0% | **40** | +9.9% | **−42.4%** | +3.1% | 0 |
| **LP tối ưu của DSS** | **4.80** | **100.0%** | **0** | +6.7% | **−10.0%** | +0.3% | 118.7 |

RPM do mỗi chính sách chọn (VND trên 1,000 lượt xem hợp lệ):

| Category | M−1 | B2 đồng loạt | DSS | DSS so với M−1 |
| --- | ---: | ---: | ---: | ---: |
| EDU | 13,200 | 10,313 | 13,223 | +0.2% |
| TECH | 12,000 | 9,376 | 10,150 | −15.4% |
| MUSIC | 10,500 | 8,204 | 7,963 | −24.2% |
| ENT | 10,000 | 7,813 | 6,503 | −35.0% |
| GENERAL | 11,000 | 8,594 | 8,825 | −19.8% |

Trung vị thay đổi khoản chi trả theo category chủ đạo của creator (tất cả các tier):

| Category | Số creator | B2 đồng loạt | DSS |
| --- | ---: | ---: | ---: |
| EDU | 294 | −26.8% | −7.4% |
| TECH | 378 | −11.9% | −6.0% |
| MUSIC | 617 | +13.2% | +9.5% |
| ENT | 998 | +20.2% | +1.2% |
| GENERAL | 713 | −4.0% | −1.3% |

**Diễn giải.**

- Giữ nguyên RPM tháng trước sẽ chi vượt **1.34 bn VND**, nên đây không phải là một lựa chọn khả thi.
- Co giãn đồng loạt vừa ngân sách nhưng đẩy **40 trên 129** creator được bảo vệ xuống dưới mức sàn, trong đó 10% tệ nhất mất hơn 42%. Creator giáo dục mất khoảng 27% trong một tháng mà khán giả của họ không hề thay đổi.
- DSS tận dụng lượng lưu lượng tăng đột biến dịp Tết ở ENT và MUSIC để giảm RPM của hai category này (creator ở đó vẫn nhận nhiều hơn vì lượt xem của họ tăng) và giữ RPM của EDU gần như không đổi. Không creator được bảo vệ nào giảm quá 10%. Chỉ **2.47%** quỹ (118.7 mn VND cho 37 creator) được trả dưới dạng tiền bù, nên khoản chi trả vẫn dựa 97.5% vào merit.
- Cái giá phải trả được thể hiện rõ: mức tăng trung vị của creator ENT giảm từ +20.2% xuống +1.2%. Việc chấp nhận điều đó hay không là phán đoán mà Head of Creator Operations đưa ra khi có bảng này trong tay.

---

## 4. Danh mục chất lượng dữ liệu

Mỗi quy tắc trở thành một kiểm thử trong pipeline. Bộ sinh dữ liệu tổng hợp cố tình chèn các lỗi này để báo cáo có thể chứng minh chúng được phát hiện.

| Nhóm | Vấn đề | Quy tắc chuẩn hóa | Kiểm thử |
| --- | --- | --- | --- |
| Quốc gia | `VN`, `VNM`, `704`, `Vietnam`, `Việt Nam` | ISO 3166-1 alpha-2 | Giá trị được chấp nhận |
| Văn bản tiếng Việt | Unicode NFC và NFD; bảng mã cũ TCVN3/VNI | Chuẩn hóa NFC khi nạp dữ liệu | Kiểm tra ở mức byte cho các phép join theo tên |
| Đơn vị | ms, s hay µs; bytes, MB hay MiB | Hậu tố `_ms`, `_bytes` | Trung vị theo từng nguồn nằm trong khoảng kỳ vọng |
| Tiền | VND hay USD; `1.234.567,89` hay `1,234,567.89`; FLOAT | DECIMAL + cột tiền tệ + tỷ giá theo ngày giao dịch | Không có cột tiền kiểu FLOAT |
| Tỷ lệ | `0.35`, `35` hay `"35%"` | [0, 1] | Kiểm tra miền giá trị |
| Phần nghìn | RPM/CPM trên 1,000 | Hậu tố `_k` | Kiểm tra bằng cách tính lại |
| Thời gian | Ranh giới ngày UTC và ICT; lệch đồng hồ; sự kiện đến trễ (≤ 72 giờ); bản ghi trùng | Ngày theo ICT; cửa sổ tính lại 3 ngày; khử trùng theo `event_id` | Dấu thời gian ở tương lai, tỷ lệ trùng lặp |
| Định danh | Thiết bị ẩn danh → người dùng đã đăng nhập; ID kiểu INT hay STRING có số 0 ở đầu | Ghép định danh (identity stitching); ID lưu dạng STRING | Dòng fact mồ côi (không khớp dimension) |
| Giá trị rỗng | `''`, `"N/A"`, `"-"`, `-1`, `0` được dùng thay cho null | NULL thực sự | Đếm giá trị đánh dấu (sentinel) theo từng cột |
| Định nghĩa chỉ số | Lượt xem hợp lệ (3 giây / 5 giây), creator đang hoạt động, lưu lượng không hợp lệ | Một từ điển chỉ số duy nhất | Mọi mart đều tham chiếu đến nó |
| Quyền riêng tư | Danh tính, dữ liệu ngân hàng và thuế của creator là dữ liệu cá nhân theo pháp luật Việt Nam (Nghị định 13/2023/NĐ-CP; Luật Bảo vệ Dữ liệu Cá nhân) | ID được ẩn danh hóa; không dùng dữ liệu creator thật | Kiểm tra văn bản pháp luật hiện hành trước khi trích dẫn |
