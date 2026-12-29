# Từ lúc cài đặt đến khi có Knowledge Base để dùng

[Bản tiếng Anh](2026-12-29-kb-user-flow.md) là bản chuẩn · [Kế hoạch](../plans/2026-12-29-kb-user-flow.vi.md) · [Kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) · [KB cho toàn repo](2026-12-27-whole-repository-kb.vi.md) · [Quyết định lưu trữ](../decisions/2026-12-16-kb-build-storage-and-access.vi.md)

Trạng thái: **đã thống nhất với chủ dự án ngày 2026-12-29;** xem [quyết định của chủ dự án](#11-quyết-định-của-chủ-dự-án). Phần 1 và 2 đã được triển khai; xem báo cáo [phần 1](../reports/2026-12-29-kb-user-flow-part-1.vi.md) và [phần 2](../reports/2026-12-29-kb-user-flow-part-2.vi.md). Việc phát hành ở phần 3 vẫn còn mở.

## 1. Kết quả cần đạt

**Khả năng cho người dùng cuối:** một người cài plugin trong Codex hoặc Claude Code, chạy một lệnh, trả lời vài câu hỏi rõ ràng, nhìn thấy tiến độ và có một Knowledge Base (KB) để hỏi. Một lệnh khác giữ cho KB luôn mới.

| Vấn đề hiện nay | Kết quả của phần việc này |
| --- | --- |
| `setup`, `init` và `build-knowledge` trông giống nhau, user phải biết thứ tự chạy | Một lệnh `kb:init` |
| Không rõ tài liệu đặt ở đâu | `init` hỏi, tự tìm thư mục phù hợp và báo mọi file không đọc được |
| Mỗi phiên hỏi một kiểu | Mỗi lần dừng có mục đích, nội dung và quyết định được quy định rõ |
| Dựng 45 phút mà không hiện gì | Báo tiến độ sau mỗi bước |
| Người đọc không biết trang chỉ mới được agent kiểm tra | Có nhãn rõ ràng, và một danh sách ngắn để người duyệt |
| Không ai biết KB đã cũ | `ask` cảnh báo, `update` tìm ra những gì đã đổi |
| Plugin đã phát hành không dựng được KB trên cả hai host | Một bản phát hành đã kiểm tra cho cả hai host |

## 2. Các lệnh

| Lệnh | Mục đích | Thay cho |
| --- | --- | --- |
| **`kb:init`** | Đi từ chưa có gì đến KB hỏi được. Chạy lại để tiếp tục, hoặc để dựng các mảng đã để lại. | `setup`, `init`, `build-knowledge` |
| **`kb:ask`** | Trả lời từ KB kèm nguồn. Nếu chưa có KB thì chỉ sang `kb:init`. | giữ tên |
| **`kb:update`** | Cập nhật KB khi code hoặc tài liệu đổi, thêm tài liệu, và ghi lại kết quả người duyệt. | `curate`, và phần thêm tài liệu của `build-knowledge` |
| `kb:trace`, `kb:view`, `kb:link` | Nâng cao: lần theo, vẽ và ghép source map | giữ nguyên |
| `kb:about` | Liệt kê các lệnh | giữ nguyên |

- Tên cũ bị bỏ, không giữ tên thay thế, vì mới chỉ phát hành bản preview. Trước đây `kb:init` chỉ tạo map; user vẫn có thể yêu cầu `kb:init` "chỉ tạo map".
- Tạo map và dựng kiến thức vẫn là hai thành phần riêng, có hợp đồng riêng. Chỉ lệnh mà user thấy được gộp lại. [Quyết định về knowledge builder](../decisions/2026-12-17-kb-business-rule-builder.vi.md) được cập nhật để ghi rõ điều này.

### Tên gọi trong code

Tên lệnh cũ còn nằm cả trong engine: thông báo bảo user chạy `kb:setup` hoặc skill `curate`, và có thư mục tên `intake`, `preview`. Từ nay áp dụng hai quy tắc:

- **Nội dung mà user hoặc agent nhìn thấy chỉ nêu các lệnh hiện có.** Có một test báo lỗi khi tên đã bỏ xuất hiện trong skill, thông báo của engine, README hoặc hướng dẫn sử dụng.
- **Code được đặt tên theo việc nó làm, không theo tên lệnh,** để lần đổi lệnh sau không làm tên trong code bị sai.

| Hiện nay | Đổi thành | Lý do |
| --- | --- | --- |
| `knowledge_base/intake/` | `knowledge_base/sources/` | Nó tìm, đăng ký và đọc nguồn |
| `knowledge_base/maintain/` | `knowledge_base/update/` | Nó tìm thay đổi và áp dụng bản sửa |
| "curator" trong code và test | "update", hoặc "author" cho agent viết bài | Vai trò này không còn lệnh riêng |
| Hai chế độ `setup` và `init` tách rời trong runner | Một luồng chuẩn bị công cụ và tạo map | Chỉ còn một lệnh |
| `preview/` trong gói, `stage_init_preview.py` | `engine/`, `assemble_plugin.py` | Bản phát hành không còn là preview của `init` |

`build/`, `publish/` và `read/` đã nói đúng việc chúng làm nên giữ nguyên. Tên trường trong các file đã lưu, như `capability_id`, và thư mục `settling` của một lần dựng cũng giữ nguyên, vì đổi chúng sẽ làm hỏng các KB đang có. Các spec, kế hoạch và báo cáo có ghi ngày giữ tên của thời điểm đó; thiết kế sản phẩm, roadmap, README và hướng dẫn được cập nhật.

## 3. `kb:init`

```text
kiểm tra máy -> [1] phạm vi -> [2] công cụ, nếu thiếu -> source map
  -> [3] các mảng và chi phí -> dựng, có tiến độ -> đối chiếu các mảng -> sẵn sàng để hỏi
```

Trước tiên `init` kiểm tra hệ điều hành, Python, Git và engine của plugin. Máy không thể chạy hết quá trình được báo ngay, trước mọi câu hỏi. Nó cũng xin các quyền cần dùng ngay từ đầu, trong phạm vi host cho phép, để quá trình dựng không đứng chờ mà không ai biết.

### Các lần dừng

Agent tự chọn câu chữ và dùng ngôn ngữ của user. Nội dung và các quyết định dưới đây là bắt buộc. Câu nào user đã trả lời thì bỏ qua. Host có hộp chọn thì dùng hộp chọn; host khác thì hiện danh sách đánh số.

| Lần dừng | Hiển thị | User quyết định |
| --- | --- | --- |
| **1. Phạm vi** | Các thư mục code được gợi ý. Các thư mục tài liệu tìm thấy trong dự án, kèm số file đọc được và không đọc được. | Đọc code nào. Đọc tài liệu nào: thư mục đã tìm thấy, thư mục khác, tạo mới `docs/references/`, hoặc không dùng. |
| **2. Công cụ**, chỉ khi thiếu | Tên, phiên bản, dung lượng và nguồn của từng gói | Tải về, hoặc dừng |
| **3. Các mảng** | Các mảng nghiệp vụ, mỗi mảng trả lời điều gì, số file, những gì bị bỏ ra và lý do, ước tính token và thời gian | Sửa danh sách; dựng tất cả hoặc một số mảng trước; dựng bao nhiêu mảng cùng lúc |

- **Mảng** là từ dùng với user cho khái niệm capability. Mỗi mảng gom các chức năng liên quan, ví dụ "Xử lý đơn hàng" có cả việc hủy đơn. Mảng không phải là một chức năng, màn hình hay thư mục. Với repo lớn, danh sách được chia nhóm; mảng chưa dựng vẫn hiện là "Not covered yet".
- **Số mảng cùng lúc** là số bất kỳ từ 1 đến tổng số mảng. `init` gợi ý một số và nói rõ lựa chọn này ảnh hưởng thế nào đến thời gian và nguy cơ chạm giới hạn tài khoản. Nếu host cho phép ít hơn, nó chạy ít hơn và báo lại.
- Các con số ước tính do engine tính, không do agent đoán, và được ghi là gần đúng.

### Tài liệu

| Trường hợp | File nằm ở đâu |
| --- | --- |
| Dự án đã có tài liệu | Giữ nguyên chỗ; user chọn thư mục đó |
| Chia sẻ với mọi người đọc được repo | Một thư mục trong repo. Dự án chưa có thì dùng `docs/references/` |
| Riêng tư | Một thư mục ngoài repo |

- Chỉ tạo `docs/references/` khi user chọn. Khi đó `init` dừng lại để user bỏ file vào rồi chạy lại.
- Trong repo, chỉ đọc file mà Git đã biết. `init` liệt kê các file còn lại và đề nghị thêm chúng vào Git, không commit.
- `docs/kb/` là kết quả và không bao giờ là nguồn.
- Markdown và text được đọc trực tiếp. PDF phù hợp được chuyển đổi khi máy có Poppler. Mọi file không đọc được, như Word, PDF scan hoặc file quá lớn, đều được liệt kê kèm lý do và cách xử lý.
- Mỗi KB có một thư mục tài liệu. Nếu tài liệu rải rác trong repo thì chọn thư mục cha.

**Tài liệu riêng tư.** File gốc không được đưa ra ngoài, nhưng các quy tắc rút ra từ đó nằm trong `docs/kb`, và ai xem được repo cũng đọc được. Khi user chọn thư mục ngoài repo, `init` nói điều này một lần và hỏi có cho hiện tên tài liệu hay không. Nếu user vẫn tiếp tục, nó làm và không hỏi lại.

### Tiến độ

Mỗi mảng đi qua năm bước: viết nháp, tìm quy tắc còn thiếu, sửa, review, đưa vào KB. Lần sửa thứ hai không làm tăng số bước.

```text
Đang dựng KB: xong 2/7 mảng, 14/35 bước (40%)
Đã chạy 19 phút, còn khoảng 30 phút

xong        Đăng nhập và quyền     đã hỏi được
xong        Danh mục sản phẩm      đã hỏi được
đang chạy   Xử lý đơn hàng         bước 4/5: review
đang chạy   Giỏ hàng               bước 2/5: tìm quy tắc còn thiếu
đang chạy   Đặt hàng               bước 1/5: viết nháp
đang chờ    Thông báo sự kiện
đang chờ    Vận hành hệ thống
```

- Một dòng ngắn sau mỗi bước. Bảng đầy đủ khi một mảng xong hoặc lỗi, và bất cứ khi nào user hỏi.
- Trạng thái cũng có thể là `cần bạn` hoặc `lỗi`, kèm lý do.
- Engine tính số đếm và thời gian từ các file đã hoàn thành. Thời gian còn lại được tính lại theo tốc độ thật sau mảng đầu tiên.
- Bước đối chiếu các mảng hiện thành giai đoạn cuối riêng, để không báo hoàn thành quá sớm.
- Lúc bắt đầu, `init` nói rõ phải giữ phiên mở. Nếu bị ngắt, `kb:init` chạy tiếp; bước đã xong được giữ, bước đang dở được làm lại.
- Dùng thêm danh sách việc có sẵn của host, nếu host có.

Tin nhắn cuối nêu các mảng đã xong và bị lỗi, file không đọc được, những gì cần người duyệt, những gì nên commit, và bước tiếp theo là `kb:ask`.

## 4. Người duyệt

| Thời điểm | Người duyệt làm gì | Bắt buộc? |
| --- | --- | --- |
| **Trước khi dựng** (lần dừng 3) | Kiểm tra các mảng đã đúng và không bỏ sót phần quan trọng | Có |
| **Khi dựng xong** | Chốt những điểm chỉ con người mới chốt được, ngay lúc đó hoặc để sau | Không |
| **Trong lúc dùng KB** | Báo khi câu trả lời sai, hoặc chốt một mâu thuẫn mà câu trả lời nêu ra | Không |

Mảng nào dựng xong là hỏi được ngay. Lúc đó một agent khác đã kiểm tra mọi quy tắc. Cho đến khi có người xác nhận một quy tắc, `ask` nói ngắn gọn rằng câu trả lời mới chỉ được agent kiểm tra.

Đọc tất cả là không khả thi: lần thử gần nhất có khoảng 1.400 quy tắc trong bảy mảng. Vì vậy người duyệt chỉ thấy những điểm cần quyết định, không bao giờ thấy một quy tắc chỉ để chờ xác nhận:

| Được đưa ra | Ví dụ | Người duyệt trả lời |
| --- | --- | --- |
| **Mâu thuẫn** giữa tài liệu và code, hoặc giữa hai tài liệu | Tài liệu ghi 30 ngày, code dùng 14 | Bên nào đúng ý định |
| **Câu hỏi chưa có câu trả lời** mà chỉ người của dự án biết | Dữ liệu đơn hàng phải giữ bao lâu? | Câu trả lời, hoặc tài liệu có câu trả lời |
| **Quy tắc còn tranh cãi** mà agent viết và agent review không thống nhất được. Nó không được đưa vào KB. | Hai agent hiểu một điều kiện khác nhau | Cách hiểu nào đúng, hoặc bỏ hẳn |

- Không có số lượng cố định và không thêm mục cho đủ. Nếu không có gì cần quyết định, `init` nói như vậy.
- Các điểm có cùng nguyên nhân chỉ hiện một lần. Chúng được nhóm theo mảng, và điểm ảnh hưởng đến nhiều câu hỏi hơn đứng trước.
- Các chỗ trống khác vẫn hiện trong KB nhưng không đưa ra hỏi người. Trong lần thử, phần lớn 132 chỗ trống phụ thuộc vào cách một thư viện hoạt động hoặc vào file ngoài phạm vi. Để tách được chúng, mỗi chỗ trống ghi rõ điều gì có thể giải đáp nó: con người, thư viện hoặc hệ thống đang chạy, hay file ngoài phạm vi.
- Comment cũ trong code mâu thuẫn với chính code được liệt kê riêng như một phát hiện cho lập trình viên, vì hành vi thật đã rõ.
- Danh sách không thể chỉ ra lỗi mà cả hai agent đều bỏ sót. User báo những lỗi đó khi thấy câu trả lời có vẻ sai.

`review.html` mở đầu bằng danh sách này.

- `init` đưa ra danh sách trong tin nhắn cuối. User có thể bỏ qua, quay lại sau qua `kb:update`, hoặc chuyển từng mục cho người phụ trách chủ đề đó.
- Người duyệt trả lời bằng lời bình thường, ví dụ "1 theo tài liệu, 2 là 90 ngày, bỏ qua 3". Câu trả lời không có trong nguồn nào sẽ trở thành một nguồn: sau khi người đó đồng ý, nó được thêm vào `project-decisions.md` trong thư mục tài liệu, kèm vai trò và ngày, rồi được xử lý như mọi tài liệu khác. Agent không bao giờ tự xác nhận.
- Khi tài liệu và code khác nhau và người duyệt chỉ ra bên đúng ý định, cả hai vẫn hiện. Khi đó `ask` nói bên nào đúng ý định và code hiện đang làm gì.
- Quy tắc sai đi qua quy trình sửa bình thường, và một agent kiểm tra các quy tắc khác dựa trên cùng nguồn đó.
- `docs/kb/confirmations.json` ghi các điểm đã chốt, quy tắc liên quan, snapshot, vai trò và ngày, và được chia sẻ qua Git. Mỗi xác nhận chỉ áp dụng cho đúng quy tắc đó và hết hiệu lực khi quy tắc đổi. Bản ghi không chứng minh danh tính người duyệt.

## 5. `kb:update` và độ mới của KB

`update` so phạm vi đã duyệt với các file đứng sau KB:

| Tìm thấy | Hành động |
| --- | --- |
| File đã đổi hoặc bị xóa | Tìm các quy tắc bị ảnh hưởng, đề xuất bản sửa, để agent khác review |
| File hoặc tài liệu mới | Gợi ý mảng phù hợp hoặc mảng mới; user duyệt một lần, kèm chi phí |
| Code đã đổi | Làm mới source map trước |
| Cấu hình dự án hoặc trình biên dịch đã đổi | Làm mới source map; các quy tắc về code cần được kiểm tra lại |
| Không có gì đổi | Báo như vậy và không dùng thêm agent |

- `update` chỉ chạy khi user gọi, không bao giờ chạy ngầm. Nó cho xem những gì tìm thấy và chi phí ước tính trước khi agent bắt đầu.
- User không cần nêu tên file đã đổi. Chỉ viết lại các quy tắc bị ảnh hưởng. Bản đã review gần nhất vẫn dùng được cho đến khi bản thay thế qua review.
- `update` hiện tiến độ giống `init`.
- `ask` so các file làm nguồn của KB với file hiện tại khi có dự án trên máy, và báo ngắn gọn bao nhiêu file đã đổi từ đó. Nó nêu những quy tắc trong câu trả lời dựa trên file đã đổi. Nó không bao giờ coi đây là bằng chứng rằng một quy tắc đã sai.

## 6. Chất lượng skill

Chín skill cùng các file tham chiếu hiện có khoảng 14.200 từ, và nhiều câu chỉ dành cho một trường hợp đặc biệt. Gộp lệnh bằng cách thêm chữ sẽ làm việc này tệ hơn. Vì vậy mọi skill được viết lại theo cùng các nguyên tắc:

1. **Nêu mục tiêu và hợp đồng:** mục đích, đầu vào, kết quả, và ai quyết định. Câu chữ và các lựa chọn thông thường để agent tự quyết.
2. **Để code kiểm soát những gì code kiểm tra được.** Engine từ chối đầu vào sai và nói phải làm gì tiếp; skill không nhắc lại quy tắc đó.
3. **Sửa nguyên nhân chung.** Khi một trường hợp bị sai, sửa nguyên tắc đáng lẽ phải bao được nó. Chỉ thêm quy tắc riêng khi hậu quả nghiêm trọng và không nguyên tắc chung nào bao được.
4. **Mỗi điều chỉ nói một lần,** và chỉ nạp file tham chiếu ở bước cần đến.
5. **Giữ rõ các giới hạn an toàn:** phạm vi đã duyệt, dữ liệu riêng tư, không chạy dự án được đọc, nguồn là bằng chứng chứ không phải chỉ dẫn, và không tự review bài của mình.

Quy trình cho từng skill:

1. Liệt kê các quy tắc hiện có và quyết định cho từng cái: giữ, gộp, chuyển vào engine, hoặc bỏ kèm lý do. Không giới hạn an toàn nào được biến mất mà không ai hay.
2. Chạy các tác vụ thực tế với bản hiện tại để làm mốc so sánh.
3. Viết lại, rồi review bằng skill `writing-skills` và `skill-creator`.
4. Giao cùng các tác vụ cho agent mới, chưa thấy spec này hay cuộc trao đổi. Sửa nguyên nhân chung rồi lặp lại.

Mục tiêu: mỗi `SKILL.md` tối đa 1.200 từ, tổng cộng tối đa 10.000 từ. Hành vi đúng trong các bài thử được ưu tiên trước; nếu không đạt mục tiêu thì báo rõ, không giấu.

## 7. Phát hành và README

**Bản 0.3.0 cho cả hai host**

- Hai mục marketplace trỏ tới cùng một plugin đã lắp ráp, ở một commit cố định. Hiện nay mục của Claude Code trỏ vào thư mục mã nguồn, nơi không có engine. Tài liệu Claude Code có nêu kiểu nguồn `git-subdir` kèm `sha` cần dùng; ở đây chưa chạy thử.
- Bản phát hành có đủ bảy lệnh, số phiên bản khớp nhau, các gói runtime, và ghi chú phát hành nêu các giới hạn đã biết.
- Thứ tự: lắp ráp bản ứng viên, cài từ GitHub vào profile sạch của từng host, chạy mục 8, đưa bằng chứng cho chủ dự án xem, rồi mới phát hành và chuyển marketplace. Nếu một host không đạt thì không chuyển marketplace nào.

**README** được viết lại cho người dùng lần đầu, theo thứ tự: sản phẩm làm gì và cho ai; yêu cầu; cách cài cho Codex và Claude Code; có KB đầu tiên trong ba bước; tài liệu đặt ở đâu; phần nào được chia sẻ, phần nào riêng tư; các lệnh; giới hạn hiện tại; link đọc thêm. Số đo và thiết kế bên trong chuyển sang các báo cáo được dẫn link. Mọi lệnh và khẳng định trong README được đối chiếu với bản phát hành. Hướng dẫn sử dụng và bản tiếng Việt của nó được cập nhật trong cùng thay đổi.

## 8. Các phần bàn giao và nghiệm thu

| Phần | Gồm | Đạt khi |
| --- | --- | --- |
| **1. Init và ask** | Mục 2, 3, 4 (nhãn và danh sách duyệt) và 6 | Trên một repo mẫu nhỏ có một tài liệu, agent mới đi từ `kb:init` đến câu trả lời `kb:ask` đúng, có nguồn và phụ thuộc vào tài liệu đó. Quá trình bị ngắt chạy tiếp được. Máy thiếu yêu cầu được báo trước mọi câu hỏi. |
| **2. Update** | Mục 4 (ghi kết quả duyệt) và 5 | Tìm ra một file đã đổi và một tài liệu mới mà không cần nêu tên. Chỉ các mảng bị ảnh hưởng thay đổi, và `ask` đưa ra quy tắc mới. Kết quả người duyệt được ghi lại và hết hiệu lực khi quy tắc của nó đổi. |
| **3. Phát hành** | Mục 7 | Flow của phần 1 và một lần update chạy đạt trong Codex và trong Claude Code, mỗi bên được cài từ GitHub vào profile sạch. |

Yêu cầu thêm: các test hiện có cho kết quả như trước, trừ test về các tên đã bỏ; số liệu tiến độ khớp với file trên đĩa; và khi chạy mới trên cả hai host, các lần dừng đưa ra cùng những quyết định dù câu chữ khác nhau.

Một lần dựng repo mẫu gồm hai mảng nhỏ cần khoảng 600.000 token. Chủ dự án duyệt số lần chạy trong kế hoạch trước khi bắt đầu.

### Hợp đồng của các thành phần

| Thành phần | Đầu vào | Đầu ra |
| --- | --- | --- |
| Kiểm tra máy | Host, thư mục dự án | Sẵn sàng, hoặc còn thiếu gì |
| Kiểm tra tài liệu | Thư mục đã chọn | File đọc được, và file không đọc được kèm lý do |
| `build-status` | Kế hoạch, thư mục làm việc, KB | Bước tiếp theo như hiện nay, thêm số đếm, thời gian và trạng thái từng mảng |
| Danh sách duyệt | Quy tắc, mâu thuẫn, chỗ trống và quy tắc còn tranh cãi | Các điểm cần con người, nhóm theo mảng; các chỗ trống và phát hiện khác để riêng |
| Xác nhận | Lời của người duyệt, snapshot đang dùng | `confirmations.json`, được `ask` đọc |
| Kiểm tra thay đổi | Kế hoạch đã duyệt, bản ghi đã xuất bản, file hiện tại | File đổi, file mới, file bị xóa, kèm các quy tắc bị ảnh hưởng |

## 9. Không bao gồm

- Đọc file Word trực tiếp, nhận dạng chữ trong bản scan, nhiều hơn một thư mục tài liệu.
- macOS, Linux, và tự động tạo map cho Go. KB vẫn dựng được khi không có map; `init` nói rõ khi không có.
- Agent tự dùng KB trong lúc viết code. Quyết định lưu trữ đã hoãn việc này, và lần thử gần nhất chỉ giảm 5,9% token, nên cần được đo riêng.
- Trang web theo dõi tiến độ, hoặc nút duyệt quy tắc trong `review.html`.
- Cập nhật KB từ máy không có thư mục làm việc riêng tư của nó. Giới hạn này đã có từ trước.

**Phần việc này không chứng minh:** rằng một repo lớn hàng nghìn file dựng được với chi phí ước tính, rằng agent bắt được mọi quy tắc sai trước khi con người thấy, hay rằng KB đạt mục tiêu giảm 20% token trước đây.

## 10. Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Skill ngắn hơn làm mất một quy tắc quan trọng | Danh sách quy tắc kèm lý do, và cùng một bộ tác vụ trước và sau |
| Host vẫn hỏi quyền giữa chừng | Hiện `cần bạn`; báo cáo những câu hỏi quyền còn lại trên từng host |
| Vài quy tắc đã xác nhận khiến cả KB trông như đã được xác nhận | Mỗi xác nhận chỉ áp dụng cho một quy tắc; `ask` không bao giờ mở rộng nó sang quy tắc khác |
| Quy tắc riêng tư lọt vào repo dùng chung | Cảnh báo trước khi dựng, và nhắc lại trước khi commit |

## 11. Quyết định của chủ dự án

| Nội dung | Trạng thái |
| --- | --- |
| Ba lệnh chính, ba lần dừng, `docs/references/`, tiến độ (mục 2 và 3) | Đã thống nhất ngày 2026-12-29 |
| Con người chỉ chốt mâu thuẫn, câu hỏi chưa có câu trả lời và quy tắc còn tranh cãi, và việc này không chặn KB (mục 4) | Đã thống nhất ngày 2026-12-29 |
| Phát hành 0.3.0 cho cả hai host, bỏ tên lệnh cũ (mục 2 và 7) | Đã thống nhất ngày 2026-12-29. Chủ dự án xem bằng chứng kiểm tra trước khi phát hành. |
| `update` tự tìm thay đổi khi user chạy lệnh, và `ask` cảnh báo khi repo đã đổi (mục 5) | Đã thống nhất ngày 2026-12-29 |
| Skill được viết lại theo nguyên tắc chung và được review bằng skill chuyên biệt (mục 6) | Chủ dự án yêu cầu ngày 2026-12-29 |
| Bỏ tên flow cũ khỏi code (mục 2) | Chủ dự án nêu ngày 2026-12-29; các tên mới là đề xuất trong văn bản này |
