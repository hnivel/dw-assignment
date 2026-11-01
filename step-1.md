# Bước 1: Mô hình quyết định và yêu cầu truy vấn

**Mục tiêu:** Viết ra dưới dạng công thức giá trị cuối cùng mà DSS quyết định (payslip cho từng creator trong tháng $m$), sau đó từ mỗi thành phần của công thức suy ra dữ liệu, field, grain (độ mịn của dữ liệu) và ngữ nghĩa thời gian mà data warehouse phải cung cấp. Bước 2 (schema) và Bước 3 (schema của các nguồn dữ liệu) được thiết kế từ tài liệu này.

---

## 1. Giá trị cuối cùng cần quyết định

Với mỗi creator $i$ và tháng mục tiêu $m$, DSS tạo ra một con số:

$$
\boxed{P_i^{\text{net}} \;=\; \underbrace{\sum_{c \in C} r_c \cdot W_{i,c}}_{\text{merit } M_i} \;+\; \underbrace{t_i}_{\text{tiền bù}} \;+\; \underbrace{A_i}_{\text{điều chỉnh sau audit}}}
$$

| Ký hiệu   | Ý nghĩa                                                                                    | Đơn vị     | Ai quyết định                              |
| --------- | ------------------------------------------------------------------------------------------ | ---------- | ------------------------------------------ |
| $r_c$     | RPM của danh mục $c$ (VND trên 1,000 lượt xem hợp lệ có trọng số)                          | VND/k-view | Bộ tối ưu đề xuất, con người ra quyết định |
| $W_{i,c}$ | Số nghìn lượt xem hợp lệ có trọng số của creator $i$ trong danh mục $c$                    | k-view     | Dữ liệu                                    |
| $t_i$     | Mức chi phí sàn cho creator được bảo vệ                                                    | VND        | Bộ tối ưu                                  |
| $A_i$     | Điều chỉnh cho các tháng trước sau khi audit gian lận được cập nhật (giá trị âm = thu hồi) | VND        | Dữ liệu                                    |

Phần còn lại của tài liệu định nghĩa từng thành phần từ dữ liệu thô (Mục 2 đến 5), phát biểu bài toán tối ưu chọn $r_c$ và $t_i$ (Mục 6), bước hậu xử lý (Mục 7), các KPI (Mục 8), rồi liệt kê các yêu cầu truy vấn suy ra được (Mục 9 đến 11).

### 1.1 Tập chỉ số và ký hiệu

| Ký hiệu     | Định nghĩa                                                                                      |
| ----------- | ----------------------------------------------------------------------------------------------- |
| $m$, $m-1$  | Tháng mục tiêu và tháng trước                                                                   |
| $D_m$       | Các ngày dương lịch của tháng $m$ theo múi giờ Asia/Ho_Chi_Minh (ICT)                           |
| $d_0(m)$    | Ngày đầu tiên của tháng $m$ (ICT)                                                               |
| $I$         | Các creator có ít nhất một lượt xem hợp lệ trong $m$ hoặc có payslip trong $m-1$                |
| $C$         | Các danh mục $\{\text{EDU}, \text{TECH}, \text{MUSIC}, \text{ENT}, \text{GENERAL}\}$            |
| $V_{i,c,d}$ | Các video của creator $i$ có danh mục ánh xạ về $c$ và có số liệu trong ngày $d$                |
| $\tau_m$    | **Thời điểm snapshot dữ liệu** của run tháng $m$: mọi input đều được đọc tại thời điểm $\tau_m$ |

### 1.2 Tham số chính sách $\theta_m$ (do con người set trên giao diện DSS)

| Ký hiệu        | Tên                                                                                    | Ví dụ             | Đã có trong `config_fund_policy`? |
| -------------- | -------------------------------------------------------------------------------------- | ----------------- | --------------------------------- |
| $B$            | Quỹ hằng tháng                                                                         | 5,000,000,000 VND | có (`budget_vnd`)                 |
| $\rho$         | Tỷ lệ quỹ dự phòng giữ lại cho gian lận phát hiện muộn                                 | 0.04              | có (`reserve_pct`)                |
| $\varphi$      | Mức chi phí sàn: creator được bảo vệ nhận ít nhất $\varphi \times$ payslip tháng trước | 0.90              | có (`floor_pct`)                  |
| $n_{\min}$     | Số video đăng trong $m$ để được tính là đang hoạt động                                 | 8                 | có (`min_videos`)                 |
| $\mu$          | Ưu tiên chiến lược: $r_{\text{EDU}} \ge \mu \, r_{\text{GENERAL}}$                     | 1.2               | có (`edu_multiplier`)             |
| $r_{\min}$     | RPM tối thiểu của mọi danh mục                                                         | 5,000 VND         | có (`rpm_min_vnd`)                |
| $\beta_{\max}$ | Thưởng tương tác tối đa                                                                | 0.20              | **chưa có**               |
| $CR_0, CR_1$   | Khoảng completion rate được ánh xạ tuyến tính sang thưởng $0 \to \beta_{\max}$         | 0.30, 0.70        | **chưa có**               |
| $\varepsilon$  | Dung sai trên tiền bù khi phá thế hòa (Mục 6.3)                                        | 0.01              | **chưa có**                       |
| $s_{\min}$     | Mục tiêu tỷ trọng merit (là KPI, không phải ràng buộc)                                 | 0.97              | **chưa có**                       |

Suy ra: ngân sách phân phối $B_d = B \,(1-\rho)$. Với các giá trị ví dụ, $B_d = 4.80$ tỷ VND.

---

## 2. Thành phần 1: lượt xem hợp lệ ròng $Q_{i,c}$

### 2.1 Trạng thái audit của một creator-ngày

Trust & Safety audit ở grain **creator × ngày**. Tại thời điểm $\tau_m$, mỗi creator-ngày $(i,d)$ ở đúng một trạng thái:

$$
a_{i,d}(\tau) \in \{\text{CLEAN}, \text{FLAGGED}, \text{SUSPENDED}, \text{PENDING}\}
$$

PENDING nghĩa là tại $\tau$ chưa có dòng audit nào được ghi nhận. Tỷ lệ lưu lượng không hợp lệ $\rho^{\text{ivt}}_{i,d}(\tau) \in [0,1]$ được xác định khi trạng thái khác PENDING. Nếu cùng một creator-ngày có nhiều dòng audit, dòng được ghi nhận gần nhất trước $\tau$ sẽ được dùng (bản ghi audit có thể bị sửa, nên nguồn phải giữ lịch sử của nó).

### 2.2 Làm sạch theo ngày

Gọi $q_{v,d}$ là số lượt xem hợp lệ (xem $\ge 5$ giây, theo từ điển metric) của video $v$ trong ngày $d$. Theo từng creator, danh mục và ngày:

$$
G_{i,c,d} = \sum_{v \in V_{i,c,d}} q_{v,d} \qquad \text{(gộp)}
$$

$$
N_{i,c,d}(\tau) =
\begin{cases}
G_{i,c,d}\,\bigl(1-\rho^{\text{ivt}}_{i,d}(\tau)\bigr) & a_{i,d}(\tau) \in \{\text{CLEAN}, \text{FLAGGED}\} \\
0 & a_{i,d}(\tau) \in \{\text{PENDING}, \text{SUSPENDED}\}
\end{cases}
\qquad \text{(ròng)}
$$

$$
H_{i,c,d}(\tau) = G_{i,c,d} \cdot \mathbb{1}[a_{i,d}(\tau) = \text{PENDING}] \qquad \text{(tạm giữ, trả sau nếu audit sạch)}
$$

CLEAN và FLAGGED là các trạng thái được chi trả. Một ngày SUSPENDED không bao giờ được chi trả (nó còn loại bỏ creator khỏi toàn bộ tháng $m$, xem Mục 4). Với mỗi creator-danh mục-ngày, $G = N + \text{invalid} + H + \text{blocked}$, trong đó invalid (không hợp lệ) $= G\rho^{\text{ivt}}$ trên các ngày được chi trả và blocked (bị chặn) $= G$ trên các ngày SUSPENDED.

### 2.3 Lượt xem trả bù sau từ các tháng trước

Các creator-ngày ở trạng thái PENDING trong snapshot của run **đã duyệt** của một tháng trước, và đã được audit trước $\tau_m$, sẽ được trả trong tháng $m$:

$$
R_{i,c}(\tau_m) = \sum_{d < d_0(m)} N_{i,c,d}(\tau_m) \cdot \mathbb{1}\bigl[a_{i,d}(\tau_{\text{paid}(d)}) = \text{PENDING} \;\wedge\; a_{i,d}(\tau_m) \ne \text{PENDING}\bigr]
$$

trong đó $\tau_{\text{paid}(d)}$ là thời điểm snapshot của run đã duyệt gần nhất có bao phủ ngày $d$ (với một ngày vẫn chờ audit sau nhiều tháng, đó là run gần nhất như vậy).

### 2.4 Số nghìn lượt xem hợp lệ ròng

$$
Q_{i,c} = \frac{1}{1000}\Bigl(\sum_{d \in D_m} N_{i,c,d}(\tau_m) + R_{i,c}(\tau_m)\Bigr)
$$

Phép chia cho 1,000 là một phần của định nghĩa: RPM tính trên 1,000 lượt xem, nên cột chứa $Q$ mang hậu tố `_k`.

---

## 3. Thành phần 2: thưởng tương tác $\beta_{i,c}$ và lượt xem có trọng số $W_{i,c}$

Nguồn cung cấp `avg_completion_rate` theo video-ngày, là giá trị trung bình trên mọi lượt phát (`raw_views`) của video đó trong ngày đó. Giá trị trung bình không cộng dồn được, nên tỷ lệ theo tháng được dựng lại bằng đúng trọng số mà nguồn đã dùng:

$$
\widehat{CR}_{i,c} = \frac{\sum_{d \in D_m} \sum_{v \in V_{i,c,d}} cr_{v,d} \cdot \text{raw}_{v,d}}{\sum_{d \in D_m} \sum_{v \in V_{i,c,d}} \text{raw}_{v,d}}
$$

$$
\beta_{i,c} = \beta_{\max} \cdot \operatorname{clip}\!\left(\frac{\widehat{CR}_{i,c} - CR_0}{CR_1 - CR_0},\, 0,\, 1\right)
$$

$$
W_{i,c} = Q_{i,c}\,(1 + \beta_{i,c})
$$

Các quyết định thiết kế:

- **Chỉ dùng completion rate, không dùng likes hay shares.** Likes và shares rất dễ fake và không nằm trong phạm vi audit lưu lượng không hợp lệ. Vì vậy `likes` và `shares` không cần cho việc tính chi trả (vẫn có thể hiển thị trong bảng thống kê của creator).
- **Không đặt cỡ mẫu tối thiểu.** Một $\widehat{CR}$ nhiễu từ creator có ít lượt xem gần như không ảnh hưởng, vì $\beta$ nhân với $Q$, vốn nhỏ đối với creator đó.
- **Lượt xem trả bù sau dùng thưởng của tháng $m$.** $R_{i,c}$ được cộng vào trước khi áp $\beta_{i,c}$, nên mỗi run có đúng một mức thưởng cho mỗi creator-danh mục.
- $\beta$ phụ thuộc vào tham số chính sách, nên được tính theo từng run, không lưu như một input cố định.

---

## 4. Thành phần 3: điều kiện chi trả và tập được bảo vệ $\Pi$

| Ký hiệu             | Định nghĩa                                                  | Quy tắc                                                                                                                               |
| ------------------- | ----------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| $\text{tier}_i$     | Tier có hiệu lực vào $d_0(m)$ (SCD2)                        | Nếu creator không có phiên bản nào hiệu lực vào $d_0(m)$ (gia nhập giữa tháng), dùng phiên bản đầu tiên bắt đầu trong $m$             |
| $\text{contract}_i$ | Trạng thái hợp đồng có hiệu lực vào $d_0(m)$ (cùng quy tắc) | Chỉ creator `ACTIVE` mới được trả                                                                                                     |
| $S_i$               | Bị đình chỉ trong $m$                                       | $S_i = 1$ nếu $a_{i,d}(\tau_m) = \text{SUSPENDED}$ với bất kỳ $d \in D_m$ nào                                                         |
| $n_i$               | Số video trong $m$ (mọi danh mục)                  | Đếm số video phân biệt có ngày đăng thuộc $D_m$; cần ngày đăng, không chỉ dựa vào các dòng số liệu                                    |
| $P^{\text{prev}}_i$ | Khoản chi trả tháng trước                                   | Khoản chi trả gộp đã duyệt của $m-1$ (merit + tiền bù, trước điều chỉnh sau audit và trước thuế). NULL = cold start (chưa có lịch sử) |

Creator đủ điều kiện:

$$
E = \{\, i \in I : \text{contract}_i = \text{ACTIVE} \;\wedge\; S_i = 0 \,\}
$$

Creator được bảo vệ (mức sàn chỉ áp dụng cho nhóm này):

$$
\Pi = \{\, i \in E : \text{tier}_i = \text{T1} \;\wedge\; n_i \ge n_{\min} \;\wedge\; P^{\text{prev}}_i > 0 \,\}
$$

Vì $P^{\text{prev}}$ đã bao gồm tiền bù của tháng trước, một creator có lượt xem tiếp tục thấp sẽ nhận $\varphi, \varphi^2, \varphi^3, \dots$ của khoản chi trả ban đầu: cơ chế bảo vệ là một bước hạ cánh mềm, không phải trợ cấp vĩnh viễn.

---

## 5. Thành phần 4: điều chỉnh sau audit $A_i$

Khi một audit được sửa sau khi tiền đã được trả (CLEAN thành FLAGGED, tỷ lệ tăng lên, hoặc ngược lại), phần chênh lệch được quyết toán trong tháng $m$ theo RPM và mức thưởng **của tháng mà lượt xem đó đã được trả**:

$$
A_i = \sum_{(c,d) \in \text{Paid}_i} r_c^{\,\text{paid}(d)} \bigl(1+\beta^{\,\text{paid}(d)}_{i,c}\bigr) \cdot \frac{N_{i,c,d}(\tau_m) - N_{i,c,d}(\tau_{\text{paid}(d)})}{1000}
$$

$\text{Paid}_i$ = các creator-danh mục-ngày đã được trả trong một run đã duyệt. Nếu một ngày được trả trong nhiều run đã duyệt (trả bù sau, rồi điều chỉnh), dùng mức giá của lần trả đầu tiên, và $N(\tau_{\text{paid}})$ là tổng lượt xem đã trả tính đến thời điểm đó. $A_i < 0$ là thu hồi, $A_i > 0$ là trả bổ sung phần trả thiếu. Tiền thu hồi được nạp lại vào quỹ dự phòng; nó không làm thay đổi $B_d$ của tháng $m$.

$A_i$ nằm ngoài bài toán tối ưu. Nó đòi hỏi warehouse phải lưu, cho mỗi run đã duyệt, bảng RPM và mọi mức thưởng creator-danh mục đã được áp dụng.

---

## 6. Bài toán tối ưu: chọn $r_c$ và $t_i$

### 6.1 Biến quyết định

- $r_c \ge 0$ với $c \in C$ (5 biến)
- $t_i \ge 0$ với $i \in \Pi$ (khoảng 130 biến); $t_i = 0$ với $i \notin \Pi$
- Merit $M_i(r) = \sum_c r_c W_{i,c}$ tuyến tính theo $r$; với $W_c = \sum_{i \in E} W_{i,c}$, tổng merit là $\sum_c r_c W_c$.

### 6.2 Ràng buộc

| #   | Ràng buộc                                                                                               | Ý nghĩa nghiệp vụ                                 |
| --- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| C1  | $\sum_{c} r_c W_c + \sum_{i \in \Pi} t_i = B_d$                                                         | Chi đúng bằng ngân sách phân phối                 |
| C2  | $\sum_c r_c W_{i,c} + t_i \ge F_i = \lceil \varphi \, P^{\text{prev}}_i \rceil \quad \forall i \in \Pi$ | Không creator được bảo vệ nào mất quá $1-\varphi$ |
| C3  | $r_{\text{EDU}} \ge \mu \, r_{\text{GENERAL}}$                                                          | Ưu tiên chiến lược cho giáo dục                   |
| C4  | $r_c \ge r_{\min} \quad \forall c$                                                                      | Không danh mục nào trở nên vô giá trị             |

### 6.3 Hàm mục tiêu (thứ tự từ điển, hai bài LP)

**Giai đoạn 1, tối đa hóa tỷ trọng merit** (tối thiểu hóa tiền bù):

$$
T^* = \min \sum_{i \in \Pi} t_i \quad \text{với ràng buộc C1 đến C4}
$$

**Giai đoạn 2, giữ RPM ổn định** trong số các nghiệm gần tốt bằng Giai đoạn 1:

$$
\min z \quad \text{với ràng buộc C1 đến C4}, \quad \sum_{i \in \Pi} t_i \le (1+\varepsilon)\,T^*, \quad \left|\frac{r_c - r^{\text{prev}}_c}{r^{\text{prev}}_c}\right| \le z \;\; \forall c
$$

(giá trị tuyệt đối được tuyến tính hóa thành hai bất đẳng thức). Giai đoạn 2 làm cho nghiệm là duy nhất và giải thích được ("mức thay đổi RPM lớn nhất tháng này là $z$").

Lý do chọn hàm mục tiêu này:

- Tiền bù là khoản chi tùy ý; mỗi VND trả dưới dạng tiền bù là một VND không được trả theo thành tích. Tối thiểu hóa tiền bù tương đương với tối đa hóa KPI tỷ trọng merit.
- Riêng C1 đến C4 có vô số nghiệm. Giai đoạn 2 chọn nghiệm gần nhất với bảng RPM tháng trước, đó chính là điều creator cảm nhận là sự ổn định.

### 6.4 Kích thước bài toán và tính khả thi

- Kích thước: khoảng 135 biến và 135 ràng buộc; giải trong vài mili giây, nên giao diện có thể giải lại mỗi khi người dùng kéo thanh trượt (phân tích what-if).
- Input cần cho solver: $W_c$ (5 số), $W_{i,c}$ và $P^{\text{prev}}_i$ với $i \in \Pi$ (khoảng 130 × 5 số), $r^{\text{prev}}_c$, và $\theta_m$. Phần tính toán nặng (Mục 2 đến 4) được làm bằng SQL; solver không bao giờ chạm vào dữ liệu mức dòng.
- Bài toán vô nghiệm khi tổng $r_{\min} W_c$ trên các danh mục vượt quá $B_d$, hoặc khi riêng C3 và C4 đã vượt ngân sách. DSS phải báo ràng buộc nào đang chặn thay vì không trả về gì.

### 6.5 Chính sách cơ sở (để so sánh trên giao diện)

| Chính sách             | $r_c$                                                                           | $t_i$   |
| ---------------------- | ------------------------------------------------------------------------------- | ------- |
| B1 Giữ RPM tháng trước | $r^{\text{prev}}_c$                                                             | 0       |
| B2 Co giãn đồng đều    | $\kappa \, r^{\text{prev}}_c$ với $\kappa = B_d / \sum_c r^{\text{prev}}_c W_c$ | 0       |
| DSS                    | Mục 6.3                                                                         | Mục 6.3 |

Cả ba dùng cùng một $W$, nên phép so sánh cô lập được tác động của chính sách.

---

## 7. Hậu xử lý

1. **Khoản chi trả gộp cuối cùng:** $P_i = M_i + t_i$ với $i \in E$; ngược lại $P_i = 0$.
2. **Làm tròn:** làm tròn $P_i$ về VND nguyên bằng phương pháp phần dư lớn nhất (largest remainder) sao cho $\sum_i \text{round}(P_i) = \text{round}(B_d)$. Vì mức sàn $F_i$ trong C2 là số nguyên, $\text{round}(P_i) \ge \lfloor P_i \rfloor \ge F_i$: việc làm tròn không bao giờ đẩy một creator được bảo vệ xuống dưới mức sàn.
3. **Điều chỉnh sau audit:** $P_i^{\text{net}} = \text{round}(P_i) + A_i$. Nếu $P_i^{\text{net}} < 0$, trả 0 và chuyển phần còn lại sang tháng sau.
4. **Phân rã theo danh mục** cho bảng kê của creator: merit theo danh mục $r_c W_{i,c}$; tiền bù và điều chỉnh hiển thị thành các dòng riêng kèm mã lý do.
5. Khấu trừ thuế thu nhập cá nhân do bộ phận Finance thực hiện ở bước sau; DSS làm việc trên số tiền gộp (trước thuế).

---

## 8. KPI dưới dạng công thức

| KPI                                  | Công thức                                                                                                                                          | Mục tiêu                     |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| Độ chính xác ngân sách               | $\sum_i \text{round}(P_i) \,/\, B_d$                                                                                                               | 99.5% đến 100.0%             |
| Số vi phạm mức sàn                   | $\lvert\{ i \in \Pi : \text{round}(P_i) < F_i \}\rvert$                                                                                            | 0                            |
| Tỷ trọng merit                       | $1 - \sum_i t_i \,/\, \sum_i P_i$                                                                                                                  | $\ge s_{\min}$               |
| Ưu tiên chiến lược                   | $r_{\text{EDU}} / r_{\text{GENERAL}}$                                                                                                              | $\ge \mu$                    |
| Thay đổi RPM lớn nhất                | $z$ từ Giai đoạn 2                                                                                                                                 | hiển thị, không đặt mục tiêu |
| Phân phối mức thay đổi chi trả       | Các phân vị của $P_i / P^{\text{prev}}_i - 1$ theo tier và theo danh mục chủ đạo                                                                   | hiển thị, không đặt mục tiêu |
| Tỷ lệ rời bỏ Tier-1 (theo quý)       | Số creator T1 đầu quý trở nên không hoạt động ($n_i < n_{\min}$ trong phần còn lại của quý) hoặc chấm dứt hợp đồng, chia cho số creator T1 đầu quý | $\le 1.5\%$                  |
| Thời gian chu kỳ quyết định          | `approved_at` trừ thời điểm chốt tháng                                                                                                             | $< 1$ ngày làm việc          |
| Tỷ lệ chờ audit (chất lượng dữ liệu) | $\sum H \,/\, \sum G$ trong $m$                                                                                                                    | cảnh báo nếu cao             |

_Danh mục chủ đạo_ của một creator = danh mục có $Q_{i,c}$ lớn nhất trong $m$ (nếu bằng nhau: theo thứ tự chữ cái).

---

## 9. Ma trận yêu cầu: từ thành phần công thức đến dữ liệu

Mỗi dòng là một yêu cầu mà Bước 2 (schema DSS) phải mô hình hóa và Bước 3 (schema của các nguồn) phải cung cấp.

| ID       | Dùng cho                                    | Field                                                                           | Chủ sở hữu nguồn                                                                    | Grain                                     | Ngữ nghĩa thời gian                                               | Quy tắc tổng hợp                                                                               |
| -------- | ------------------------------------------- | ------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- | ----------------------------------------- | ----------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| R-VIEW-1 | $G$                                         | `qualified_views_gt_5s`                                                         | Video analytics                                                                     | video × ngày ICT                          | Ngày ICT; đóng băng tại watermark chốt tháng                      | Cộng dồn được (SUM)                                                                            |
| R-VIEW-2 | $\widehat{CR}$                              | `avg_completion_rate`, `raw_views`                                              | Video analytics                                                                     | video × ngày ICT                          | Như trên                                                          | Lưu $\sum cr \cdot raw$ và $\sum raw$; không bao giờ lấy trung bình của các giá trị trung bình |
| R-VIEW-3 | $V_{i,c,d}$                                 | `creator_id`, `raw_category_id` theo video-ngày                                 | Video analytics                                                                     | video × ngày ICT                          | Danh mục như được ghi nhận trong ngày đó                          | Ánh xạ qua `map_category`; không ánh xạ được thì về GENERAL                                    |
| R-VID-1  | $n_i$                                       | `video_id`, `creator_id`, `published_at`                                        | Video analytics (**thiếu**: hiện chưa có dimension video)                           | video                                     | Thời điểm đăng theo UTC, quy đổi sang ngày ICT                    | COUNT DISTINCT                                                                                 |
| R-AUD-1  | $a_{i,d}$, $\rho^{\text{ivt}}$, $S_i$       | `account_status`, `invalid_traffic_ratio`                                       | Trust & Safety                                                                      | creator × ngày ICT                        | Ngày phát sinh lưu lượng                                          | Tỷ lệ không cộng dồn được; áp theo từng ngày                                                   |
| R-AUD-2  | Đọc as-of, $R$, $A$                         | `recorded_at` (và thông tin bị thay thế) của mỗi dòng audit                     | Trust & Safety (**thiếu**: hiện mỗi creator-ngày chỉ có một dòng, không có lịch sử) | creator × ngày × phiên bản                | Song thời gian (bi-temporal): ngày lưu lượng + thời điểm ghi nhận | Phiên bản mới nhất có `recorded_at` $\le \tau$                                                 |
| R-CRT-1  | $\text{tier}_i$, $\text{contract}_i$        | `tier`, `contract_status`, `valid_from`, `valid_to`                             | Creator CRM                                                                         | creator × phiên bản (SCD2)                | Ngày hiệu lực; phiên bản hiệu lực vào $d_0(m)$                    | không áp dụng                                                                                  |
| R-PAY-1  | $P^{\text{prev}}$                           | `payout_vnd`, `topup_vnd` của tháng $m-1$                                       | Finance                                                                             | creator × tháng                           | Khoản chi trả đã duyệt, gộp                                       | không áp dụng                                                                                  |
| R-POL-1  | $\theta_m$                                  | Mọi tham số ở Mục 1.2                                                           | Giao diện DSS                                                                       | phiên bản chính sách                      | Bất biến khi đã được một run sử dụng                              | không áp dụng                                                                                  |
| R-RUN-1  | $r^{\text{prev}}$, B1, B2, Giai đoạn 2, $A$ | Bảng RPM của mọi run đã duyệt                                                   | DSS (**thiếu**: Finance chỉ lưu khoản chi trả, không lưu RPM)                       | run × danh mục                            | Theo run                                                          | không áp dụng                                                                                  |
| R-RUN-2  | $A$                                         | $\beta_{i,c}$ và $N_{i,c,d}(\tau_{\text{paid}})$ thực tế đã trả                 | DSS                                                                                 | run × creator × danh mục (× ngày cho $N$) | Theo run đã duyệt                                                 | không áp dụng                                                                                  |
| R-RUN-3  | $\tau$, khả năng tái lập                    | Thời điểm snapshot, watermark lượt xem, phiên bản chính sách, trạng thái solver | DSS                                                                                 | run                                       | Theo run                                                          | không áp dụng                                                                                  |
| R-MAP-1  | $c$                                         | `raw_category_id` sang `std_category`                                           | Dữ liệu tham chiếu                                                                  | danh mục thô                              | Có phiên bản nếu ánh xạ thay đổi                                  | không áp dụng                                                                                  |

Các field có trong nguồn nhưng **không cần** cho việc tính chi trả: `likes`, `shares` (chỉ cho bảng kê), `handle` (chỉ để hiển thị), `country` (hiện không phải là chiều chính sách).

---

## 10. Danh mục truy vấn (những câu hỏi DSS phải trả lời)

| ID  | Câu hỏi                                                                                                                                      | Input (Mục 9)                      | Grain đầu ra                             | Khi nào                           | Độ trễ           |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- | ---------------------------------------- | --------------------------------- | ---------------- |
| Q1  | Dựng snapshot input của tháng: $G$, $N$, $H$, $R$, $\sum cr \cdot raw$, $\sum raw$ theo creator × danh mục                                   | R-VIEW-_, R-AUD-_, R-MAP-1         | creator × danh mục                       | Một lần cho mỗi snapshot $\tau_m$ | Vài phút (batch) |
| Q2  | Input mức creator: tier, hợp đồng, $S_i$, $n_i$, $P^{\text{prev}}$, danh mục chủ đạo                                                         | R-CRT-1, R-VID-1, R-AUD-1, R-PAY-1 | creator                                  | Một lần cho mỗi snapshot          | Vài phút         |
| Q3  | Input cho solver theo một chính sách: $\beta$, $W_{i,c}$, $W_c$, $\Pi$, $r^{\text{prev}}$                                                    | Q1, Q2, R-POL-1, R-RUN-1           | danh mục; creator được bảo vệ × danh mục | Mỗi lần what-if                   | < 1 giây         |
| Q4  | Đánh giá một run: $P_i$, $t_i$, KPI (Mục 8) cho DSS, B1, B2                                                                                  | Q3 + kết quả solver                | run; creator                             | Mỗi lần what-if                   | < 1 giây         |
| Q5  | So sánh các run cạnh nhau (bảng KPI, bảng RPM)                                                                                               | Q4 của nhiều run                   | run × KPI; run × danh mục                | Cuộc họp duyệt                    | < 1 giây         |
| Q6  | Phân phối mức thay đổi chi trả theo tier và theo danh mục chủ đạo (trung vị, p10, số dưới mức sàn)                                           | Q4                                 | run × tier; run × danh mục               | Cuộc họp duyệt                    | < 2 giây         |
| Q7  | Giải thích một creator: lượt xem, phần gian lận bị loại, phần chờ audit, thưởng, merit theo danh mục, lý do tiền bù, điều chỉnh              | Q1 đến Q4                          | creator × danh mục                       | Theo yêu cầu                      | < 2 giây         |
| Q8  | Điều chỉnh sau audit $A_i$ từ các audit được sửa                                                                                             | R-AUD-2, R-RUN-2                   | creator (× ngày khi xem chi tiết)        | Một lần cho mỗi snapshot          | Vài phút         |
| Q9  | Cổng chất lượng dữ liệu: tỷ lệ danh mục không ánh xạ được > 2%, tỷ lệ chờ audit, kiểm tra đơn vị phần nghìn, kiểm tra tổng, giá trị sentinel | Tất cả                             | kiểm tra                                 | Trước mỗi lần duyệt               | Vài phút         |
| Q10 | Tỷ lệ rời bỏ Tier-1 theo quý                                                                                                                 | R-CRT-1, R-VID-1                   | quý                                      | Hằng quý                          | Vài phút         |
| Q11 | Duyệt: đóng băng run được chọn, xuất file chi trả cho Finance                                                                                | Q4                                 | creator                                  | Mỗi tháng một lần                 | không áp dụng    |

Q3 đến Q7 là truy vấn tương tác và không được quét dữ liệu mức dòng: chúng chỉ đọc các snapshot đã tính sẵn (Q1, Q2), khoảng 3,600 dòng creator-danh mục và 3,000 dòng creator mỗi tháng.

---

## 11. Yêu cầu phi chức năng suy ra từ mô hình

| Yêu cầu                                                                                                                                                            | Lý do trong mô hình                                                                                             |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------- |
| **Khả năng tái lập (đọc as-of).** Mỗi run lưu $\tau$, watermark lượt xem và phiên bản chính sách; chạy lại cho ra đúng khoản chi trả cũ                            | $R$ và $A$ so sánh hai snapshot; Finance và creator có thể khiếu nại một khoản tiền nhiều tháng sau             |
| **Lưu trữ cộng dồn được.** Lưu các tổng ($G$, $N$, $H$, $\sum cr \cdot raw$, $\sum raw$), tính tỷ lệ lúc truy vấn                                                  | $\widehat{CR}$ và tỷ lệ gian lận không cộng dồn được; lưu sẵn giá trị trung bình làm Q1 sai ở mọi grain thô hơn |
| **Tách phần độc lập và phụ thuộc chính sách.** $Q$, $n_i$, tier, $P^{\text{prev}}$ tính một lần cho mỗi snapshot; $\beta$, $W$, $\Pi$, $r$, $t$ tính theo từng run | Nhiều run what-if dùng chung một snapshot; tính lại input cho mỗi run sẽ phá mục tiêu < 1 giây                  |
| **Run đã duyệt là bất biến.** Mỗi tháng đúng một run đã duyệt; bảng RPM và bảng thưởng được giữ vĩnh viễn                                                          | $r^{\text{prev}}$, B1, B2, Giai đoạn 2 và $A$ đọc chúng                                                         |
| **Độ chính xác tiền tệ.** Khoản chi trả dùng `DECIMAL(18,0)`; RPM và merit chưa làm tròn có phần thập phân; không bao giờ dùng `FLOAT`                             | Làm tròn theo phần dư lớn nhất phải tái tạo chính xác $B_d$                                                     |
| **Đơn vị tường minh.** `_k` cho nghìn lượt xem, `_vnd` cho tiền, tỷ lệ trong [0, 1]                                                                                | Thiếu một phép /1000 sẽ trả dư 1,000 lần (Mục 12)                                                               |
| **Đóng băng lượt xem sau khi chốt tháng.** Sự kiện lượt xem đến muộn sau watermark không được áp vào tháng đã chốt                                                 | Nếu không, $R$ và $A$ sẽ trộn lẫn việc sửa audit gian lận với việc sửa số lượt xem                              |

---

## 12. Ví dụ minh họa (kiểm tra tính hợp lý của công thức)

Creator X, danh mục ENT, hai ngày, $\beta_{\max} = 0.20$, $CR_0 = 0.30$, $CR_1 = 0.70$, $r_{\text{ENT}} = 6{,}503$ VND, $\varphi = 0.9$.

| Ngày     |           $G$ | Audit   | $\rho^{\text{ivt}}$ | $N = G(1-\rho)$ |
| -------- | ------------: | ------- | ------------------: | --------------: |
| 1        |        10,000 | FLAGGED |                0.50 |           5,000 |
| 2        |     2,000,000 | CLEAN   |                0.01 |       1,980,000 |
| **Tổng** | **2,010,000** |         |                     |   **1,985,000** |

- **Tỷ lệ theo từng ngày (đúng):** $N = 1{,}985{,}000$. Nếu dùng tỷ lệ trung bình tháng $(0.50 + 0.01)/2 = 0.255$ thì được $2{,}010{,}000 \times 0.745 = 1{,}497{,}450$, tức loại bỏ nhầm 487,550 lượt xem hợp lệ (khoảng 25%).
- $Q = 1{,}985$ nghìn lượt xem. Với $\widehat{CR} = 0.60$: $\beta = 0.20 \times (0.60 - 0.30)/0.40 = 0.15$, nên $W = 1{,}985 \times 1.15 = 2{,}282.75$.
- Merit $M = 6{,}503 \times 2{,}282.75 = 14{,}844{,}723.25$ VND (khoảng 14.84 triệu).
- Nếu X được bảo vệ với $P^{\text{prev}} = 18{,}000{,}000$: mức sàn $= 16{,}200{,}000$, nên $t = 1{,}355{,}276.75$ VND và $P = 16{,}200{,}000$.
- **Kiểm tra đơn vị phần nghìn:** quên phép /1000 sẽ cho $M \approx 14.84$ tỷ VND cho riêng creator này, khoảng ba lần toàn bộ quỹ. Q9 kiểm tra $M \approx Q_k \times r \times (1+\beta)$.

---

## 13. Các quyết định còn mở cho nhóm

1. Creator bị đình chỉ _sau khi_ đã được trả có mất cả tháng không? Mô hình trên chỉ thu hồi những ngày có audit chuyển thành SUSPENDED ($N$ của các ngày đó về 0) và phần không hợp lệ tăng thêm của các ngày FLAGGED được sửa.
2. Creator Tier-1 cold start: không được bảo vệ trong tháng đầu (lựa chọn hiện tại) hay được bảo vệ ở mức p25 khoản chi trả Tier-1.
3. Hợp đồng kết thúc giữa tháng: trả cả tháng (quy tắc hiện tại, trạng thái tại $d_0(m)$) hay chỉ trả cho các ngày còn hợp đồng.
4. Đòn bẩy bổ sung tùy chọn: giới hạn mức tăng RPM, $r_c \le (1+\delta)\,r^{\text{prev}}_c$, để bộ tối ưu không đẩy RPM của một danh mục lên quá mạnh trong tháng có cú sốc lưu lượng.
5. Số liệu ở Mục 3.8 của đề xuất đến từ bản prototype; chúng sẽ được tính lại đúng theo mô hình này ở Bước 5.
