# Báo cáo nghiệm thu KB cho toàn repository

[Bản tiếng Anh](2026-12-27-whole-repository-kb.md) là bản chuẩn · [Spec và các gate](../specs/2026-12-27-whole-repository-kb.vi.md) · [Kế hoạch](../plans/2026-12-27-whole-repository-kb.vi.md)

Ngày: 2026-12-27. Kết quả: **chưa đạt nghiệm thu, chỉ vì W4**. Ở [lượt mới nhất](#lượt-thứ-ba-đọc-từng-câu-hỏi-và-lượt-mở-lại-hẹp-hơn), KB trả lời đúng 14 trên 14 câu hỏi mới, bằng với đọc nguồn (W3), và không thấy phát biểu sai nào (W2). Token giảm 5,9% thay vì mức yêu cầu 20% (W4). Hai lượt trước ở dưới giữ nguyên như đã ghi.

## Đã thử gì

Một repository .NET công khai mà dự án chưa từng dùng, ở một commit cố định: 1.051 file trong source map. Plugin đã đóng gói được cài vào Claude Code từ marketplace trên máy và chỉ dùng qua các skill: setup, build, ask, curate. Việc cài vào Codex đã được kiểm tra, nhưng lần build chạy trong Claude Code. Chưa thử cài từ GitHub.

Source map xác định được 1.069 trên 7.963 lời gọi (13%), và 66 package không có sẵn, nên map giúp tìm đường nhưng không chứng minh được phần lớn quan hệ.

## Kết quả

| Gate | Kết quả | Bằng chứng |
| --- | --- | --- |
| W1 độ phủ | Đạt | Mọi file trong phạm vi đã được gán hoặc loại trừ. Bảy chức năng được đăng trong một lượt 47 phút, ba chức năng cùng lúc: 1.117 claim, 191 gap còn mở. Lần review đầu từ chối 51 claim, lần hai không từ chối claim nào. |
| W2 tính đúng | Không đạt | So sánh các trang đã đăng tìm ra sáu mâu thuẫn. Ít nhất ba chỗ cần sửa trang. |
| W3 câu trả lời | Không đạt | 14 câu hỏi mới, chấm mù theo đáp án viết từ source: 12/14 khi dùng KB, 14/14 khi không dùng. |
| W4 chi phí | Đạt | Trung vị giảm 24,8% token mỗi câu; thời gian trung vị 14 giây thay vì 29 giây. Tiền không giảm: 7,18 so với 6,73 USD cho toàn bộ câu hỏi. |
| W5 cập nhật | Đạt | Một cấu hình thay đổi đánh dấu đúng 3 trên 1.117 claim. Hai claim được sửa và do một agent khác review; sáu snapshot còn lại giống hệt từng byte. |

Lần build tốn khoảng 46 USD: 57,7 triệu token được xử lý, phần lớn từ cache.

## Vì sao hai câu trả lời sai

Mỗi agent viết chỉ được đọc các file của chức năng mình. Khi một quy tắc phụ thuộc vào file ở nơi khác, trang ghi một gap, dù trang khác có thể đã trả lời. Trong 191 gap, 112 gap nhắc tới file ngoài chức năng, và ít nhất 25 gap đã được trang khác giải quyết. Cả hai câu sai đều thuộc loại này. Các mâu thuẫn có cùng nguyên nhân.

## Lượt thứ hai trên toàn repository

Agent viết và agent review giờ được đọc mọi file của kế hoạch đã duyệt. Mỗi trang đã đăng được mở lại một lần, sửa, và do một agent riêng review. Các gate khác không được đo lại.

| | Lượt đầu | Sau lượt thứ hai |
| --- | --- | --- |
| Claim, gap còn mở | 1.117 và 191 | 1.388 và 133; 85 claim cũ được sửa |
| Mâu thuẫn giữa các trang | 6 | 3 là claim sai và đã sửa; ở 3 chỗ chính các nguồn khác nhau, và cả hai phía được hiện ra |
| Câu trả lời đúng (W3) | KB 12, nguồn 14 trên 14 | KB 13 hoặc 12, tùy người chấm; nguồn 14 trên 14 |
| Phát biểu sai trong câu trả lời từ KB | 1 | 0 |
| Trung vị mức giảm token (W4) | 24,8% | 4,3%; -3% với câu cần nhiều mảng |
| Thời gian trung vị mỗi câu | 14 giây, nguồn 29 giây | 16 giây, nguồn 29 giây |
| Chi phí mọi câu trả lời | 7,18 USD, nguồn 6,73 | 8,53 USD, nguồn 6,10 |

14 câu hỏi là câu mới, và bảy câu thay vì năm câu cần nhiều mảng, nên không so sánh trực tiếp hai lượt được. Một agent soạn câu hỏi từ source mà không xem KB. Hai agent chấm độc lập, không được cho biết câu nào dùng KB; kiểu trích dẫn vẫn có thể để lộ.

- Một câu bị cả hai người chấm cho là sai. Câu đó nói chưa xác định được, vì kế hoạch đã duyệt loại trừ đúng file trả lời nó. Việc loại trừ xảy ra lúc lập danh sách chức năng, nên không bước nào sau đó sửa được.
- Một câu ở ranh giới. Câu đó nói không có cảnh báo nào được ghi nhận, thay vì nói là không có cảnh báo.
- Các trang dài thêm khoảng một phần tư. Người đọc mở cả trang, nên câu cần nhiều mảng giờ phải đọc nhiều ngang với đọc nguồn.
- Lượt này mất 20 phút và khoảng 49 USD, bằng lần tạo đầu.
- Trong vài lần tìm kiếm, agent cũng chạm tới file bị loại trừ. Họ báo rằng không claim nào dựa vào chúng.
- Agent review chưa trả lại được gap có câu trả lời. Phần này được thêm sau lượt chạy và mới chỉ có test giả lập.

## Lượt thứ ba: đọc từng câu hỏi và lượt mở lại hẹp hơn

Có ba thay đổi sau lượt thứ hai. Kế hoạch không còn loại trừ file đứng sau câu trả lời sai. Lượt mở lại chỉ mở những trang có mâu thuẫn được nêu hoặc có gap trả lời được. Người đọc mở một file ngắn cho mỗi câu hỏi thay vì cả trang. KB không được tạo lại: các trang được đăng ở dạng mới mà không dùng model, sau đó một agent so sánh chúng, và bốn trên bảy trang được sửa và review.

| Gate | Kết quả | Bằng chứng |
| --- | --- | --- |
| W1 độ phủ | Đạt | Mọi file của kế hoạch đã sửa đều được phân công hoặc loại trừ. |
| W2 độ đúng | Đạt | Lượt so sánh tìm thấy một claim sai, đã sửa trước khi hỏi, và một mâu thuẫn trong chính các nguồn, giờ đã hiện trên trang. Hai agent chấm không thấy phát biểu sai nào trong câu trả lời từ KB. |
| W3 câu trả lời | Đạt | 14 trên 14 với KB và 14 trên 14 từ nguồn, theo cả hai agent chấm. |
| W4 chi phí | **Không đạt** | Trung vị mức giảm token mỗi câu là 5,9%, từ -21% đến 55%. |
| W5 cập nhật | Không đo lại | Đã đạt ở lượt đầu. |

| | KB | Nguồn |
| --- | --- | --- |
| Token cho mọi câu hỏi | 1,86 triệu | 2,21 triệu (KB thấp hơn 16%) |
| Thời gian trung vị mỗi câu | 18 giây | 30 giây |
| Chi phí mọi câu trả lời | 4,37 USD | 5,42 USD |

- Các câu hỏi là câu mới: năm câu cho một mảng, bảy câu cần nhiều mảng, và hai câu mà nguồn không trả lời được. Cách làm giống lượt thứ hai.
- **Lượt mở lại hẹp hơn tốn 8,45 USD cho bốn trang**, gồm cả một lần sửa, thay vì khoảng 49 USD cho bảy trang. Số này chưa gồm lượt so sánh trước đó, vì chi phí của nó không được lưu lại.
- Mỗi request mang theo khoảng 30.000 token chỉ dẫn của host, và câu trả lời KB ngắn nhất cần ba request. Mức sàn vì vậy khoảng 107.000 token. Vài câu hỏi trả lời từ nguồn chỉ tốn hơn mức đó một chút, hoặc ít hơn.
- Năm câu trả lời cần thêm request. Ở vài câu, nhiều file được in bằng một lệnh, host cắt bớt kết quả, và chúng phải được đọc lại. Hướng dẫn giờ yêu cầu đọc từng file. Khi lặp lại năm câu đó, token giảm ở bốn câu và tăng ở một câu. Lúc ấy các câu này đã bị biết, nên kết quả ở trên không tính chúng.
- Trong một lần review, agent mở một file cấu hình bị loại trừ. Agent đã báo lại và không dùng file đó.

## Giới hạn

- Một repository và một lần build. Lượt thứ ba sửa lại lần build đó; nó không cho biết một lần build mới với hướng dẫn hiện tại sẽ ra sao. Lượt đầu chỉ có một agent chấm. Kiểu trích dẫn có thể để lộ câu trả lời nào dùng KB, nên việc chấm chỉ mù ở mức yếu.
- Cả ba bộ câu hỏi giờ đã bị biết. Lần thử lại cần câu hỏi mới.
- Chỉ máy giữ thư mục làm việc riêng tư mới cập nhật được KB, vì các bản ghi ở đó chứa đường dẫn tuyệt đối.

## Đã sửa trong lúc thử

- Setup dừng khi gặp framework và SDK của project mà máy không có. Giờ setup dùng bản tham chiếu gần nhất đã cài và nói rõ điều đó.
- Trang bị engine từ chối có thêm một bản nháp rồi được ghi là thất bại, nên agent viết và agent review không lặp mãi.
- Lần cập nhật để lại cảnh báo cũ trong file trạng thái. Giờ cảnh báo đó được thay.
- Map, các trang và trang xem quy tắc cạnh nguồn ở ba nơi. Giờ tất cả ở `docs/kb`, và mỗi lần đăng sẽ ghi lại trang "Kiểm tra KB".
- Git trên Windows đổi ký tự xuống dòng, nên một bản clone mới coi các trang là bị hỏng. Giờ thư mục có quy tắc ngăn việc này; đã commit và clone thử KB này thành công.
