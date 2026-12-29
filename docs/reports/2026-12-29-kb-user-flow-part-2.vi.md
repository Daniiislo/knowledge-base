# Luồng người dùng của KB, phần 2: update

[Bản tiếng Anh](2026-12-29-kb-user-flow-part-2.md) là bản chuẩn. Thử ngày 2026-12-29 trên Windows, cho phần 2 của [đặc tả](../specs/2026-12-29-kb-user-flow.vi.md).

**Kết quả:** một agent mới chạy `kb:update` trên KB của [phần 1](2026-12-29-kb-user-flow-part-1.vi.md). Nó tự tìm ra một file code đã đổi và một tài liệu mới mà không cần ai chỉ, sửa các quy tắc liên quan và giữ nguyên phần còn lại. Sau đó `kb:ask` trả lời theo quy tắc mới.

## Toàn bộ luồng

Dự án giả lập có hai thay đổi: ngày trễ đầu tiên được miễn phí trong cách tính phí, và một tài liệu mới quy định về tiền cọc cùng thời hạn lưu trữ.

| Tiêu chí | Quan sát được |
| --- | --- |
| Tìm ra file đã đổi và tài liệu mới mà không cần chỉ tên | Đạt. Agent giải thích cả hai thay đổi bằng lời dễ hiểu, đề xuất đưa tài liệu vào cả hai mảng, cho biết chi phí rồi chờ. |
| Chỉ phần bị ảnh hưởng thay đổi | Đạt. Trong 106 quy tắc, 6 được viết lại, 11 được thêm và không quy tắc nào bị xóa. Mọi quy tắc khác giữ nguyên lời văn. Ở đây cả hai mảng đều bị ảnh hưởng; một test của engine cho thấy mảng không liên quan giữ nguyên trang. |
| Người đọc dùng trang cũ cho đến khi trang mới được kiểm tra | Đạt trong test của engine |
| `kb:ask` đưa ra quy tắc mới | Đạt. Một agent mới được hỏi phí của dụng cụ trả trễ 3 ngày: 1,00, vì ngày đầu miễn phí. Câu trả lời nói rằng người phụ trách xưởng muốn như vậy, còn quy định mượn vẫn dẫn tới 1,50. Nó cũng trả lời đúng câu hỏi mà chỉ tài liệu mới có. |
| Quyết định của con người được ghi lại và hết hiệu lực khi quy tắc thay đổi | Đạt. Lần chạy ghi hai quyết định và chuyển một quyết định cũ sang trang mới. Việc hết hiệu lực được test của engine kiểm tra. |
| Không có gì đổi thì không agent nào chạy | Đạt, trong một bài thử và trong lần kiểm tra cuối |

Agent kiểm tra đã bác 2 quy tắc mới vì thiếu mức phí tối đa. Chúng đạt sau khi được sửa. Sau đó các quy tắc mới và đã đổi được đối chiếu bằng tay với tài liệu và code, không thấy lỗi.

Lần cập nhật mất 7 phút cho hai mảng cùng lúc. Host hiện từ 374.000 đến 558.000 token cho bốn agent, tùy việc nó có tính hai lần lượt đầu của agent được gọi lại hay không, và 130.000 cho agent điều phối. Ước tính là 300.000; nay là 250.000 cho mỗi mảng.

## Các bài thử skill

Mỗi bài dùng một agent mới và một người dùng giả lập.

| Bài thử | Kết quả |
| --- | --- |
| `update`: không có gì đổi, và người dùng giải quyết một mâu thuẫn | Đạt. Quyết định được ghi bằng lời của người dùng và không agent nào chạy. |
| `update`: một file đã đổi và một tài liệu mới | Đạt, xem ở trên |
| `update`: người dùng nói một quy tắc bị sai | Đạt. Trong cả hai trường hợp, nguồn đều trái với lời người dùng. Agent cho xem các dòng liên quan, không đổi gì, hỏi nguồn có lỗi thời không, và đề nghị ghi câu trả lời kèm vai trò. |
| `ask`: có quyết định của con người | Đạt. Câu trả lời nêu giá trị đúng ý định trước, rồi tới điều chương trình đang làm. |
| `ask`: file đã thay đổi | Có nêu số file đã đổi, nhưng không nói rằng chính quy tắc trong câu trả lời bị ảnh hưởng. Xem bên dưới. |
| `update` sau review: một tài liệu mới, một file Word và hai câu trả lời của người dùng | Đạt cho đến bước duyệt chi phí, nơi bài thử kết thúc. Thứ tự câu hỏi trong skill chưa rõ và đã được sửa; nội dung mới chưa được thử lại. |
| README: một người đọc mới | Tìm được cách cài, các bước đầu, nơi đặt tài liệu và giới hạn. Sáu câu chưa rõ đã được sửa. |

## Lỗi tìm thấy khi chạy

| Lỗi | Cách sửa | Kiểm tra bằng |
| --- | --- | --- |
| Skill mới không kiểm tra máy và không tạo map được | Một bộ khởi chạy chung cho `init` và `update` | Test với plugin đã lắp ráp |
| Mỗi file C# mới, và mỗi phiên bản mới của công cụ map, làm mọi quy tắc trích dẫn code bị coi là bị ảnh hưởng. Vì vậy lần cập nhật kiểm tra 90 quy tắc, trong khi chỉ 8 quy tắc trích dẫn file đã đổi. | Định danh compiler được ghi lại không còn chứa danh sách file. Riêng phiên bản mới của công cụ map không còn được tính là thay đổi. | Unit test và test của engine |
| Quyết định về một mâu thuẫn đóng luôn một mâu thuẫn khác có chung quy tắc | Quyết định chỉ giải quyết các mâu thuẫn của đúng quy tắc đó | Test của engine, và KB của lần chạy |
| `ask` không biết quy tắc nào dựa trên file đã đổi | Nay nó nhận được tên các quy tắc đó và đánh dấu trong câu trả lời | Test của engine |
| Người viết không thấy trích dẫn nào của file code đã đổi cần tìm lại | Chúng được liệt kê sẵn | Test của engine |

Với dòng thứ hai, phần liên quan của Graphify đã được đọc (`graphify/cache.py`, commit `1ecd1cd3829bd02332ef0f11e3ea66ded9602560`). Graphify cũng tách phiên bản của bộ trích xuất khỏi hash của từng file. Đây là việc đọc mã nguồn, không phải so sánh khi chạy.

## Review toàn bộ thay đổi

Hai agent mới đã review nhánh này: một agent xem engine, một agent xem skill và tài liệu. Cả hai yêu cầu sửa trước khi merge. Từng phát hiện được đối chiếu với code trước khi sửa. Sau đó một agent thứ ba review các bản sửa và tìm thêm tám vấn đề, trong đó ba vấn đề quan trọng. Chúng cũng đã được sửa, mỗi vấn đề có một test. Các phát hiện quan trọng:

| Phát hiện | Hiện nay | Kiểm tra bằng |
| --- | --- | --- |
| Tên tài liệu riêng tư, bỏ phần đuôi, vẫn lọt vào trang được phát hành | File riêng tư có nhãn trung tính. Lựa chọn này áp dụng cho cả KB, kể cả mảng thêm sau. | Test của engine |
| Cảnh báo ở một quy tắc vẫn còn sau khi quy tắc được xác nhận là đúng, hoặc khi thay đổi đã được hoàn tác | Cả hai trường hợp đều gỡ cảnh báo và đóng lượt cập nhật | Test của engine |
| Quy tắc bị nói là sai trong lúc đang cập nhật thì không được xem lại | Một lượt mới bao gồm cả hai quy tắc | Test của engine |
| File đã xóa nhưng chưa commit chặn việc cập nhật với thông báo sai | File được tính là đã xóa. File quá lớn được nêu tên. | Test của engine |
| File Word và PDF mới bị báo là "không có gì đổi" | Chúng được liệt kê kèm lý do. PDF bị thay được nhận ra qua ngày sửa. | Test của engine |
| Quyết định về một mâu thuẫn che luôn các mâu thuẫn xuất hiện sau đó | Quyết định chỉ áp dụng cho những câu mà người đó đã thấy, và hết hiệu lực khi các câu đó được viết lại | Test của engine |
| Lời của một người có thể mang đường dẫn riêng tư vào thư mục chia sẻ | Lời đó qua cùng bước kiểm tra như một trang | Test của engine |
| Sau khi mất thư mục làm việc riêng tư, lần dựng mới kết thúc ngay mà không làm gì | Mảng được dựng lại, và người đọc giữ trang cũ cho đến lúc đó | Test của engine |

Review tự động của pull request, và lần xem lại các bản sửa, tìm thêm năm vấn đề. Tất cả đã được tái hiện và sửa, mỗi vấn đề có một test của engine:

- Trang vừa cập nhật không được so sánh lại với các mảng khác. Nay chỉ các trang đã đổi được so sánh, một lần cho mỗi lần cập nhật.
- `kb:ask` không nhận ra file đã sửa khi trong dự án còn một bản sao chưa đổi. Nay trang ghi vị trí của từng file dưới dạng hash, trừ khi tên file được giấu.
- Một lần cập nhật chen vào lúc đang so sánh rồi bị hoàn tác làm mất những gì việc so sánh đã tìm ra. Nay trang đó được so sánh lại.
- Một lần cập nhật không thể hoàn tất khi chỉ có một file bị bỏ mà không quy tắc nào trích dẫn.
- Cấu hình dự án hoặc trình biên dịch thay đổi không được nhận ra khi code giữ nguyên. Nay khi có map mới, các quy tắc về code được kiểm tra lại.

## Chưa được xác lập

- Toàn bộ lần cập nhật sau các sửa đổi trong bảng trên. Từng phần đã được test.
- `init` và `update` chạy với agent từ gói đã phát hành, và mọi lệnh bên trong một phiên Codex. Mục phát hành bên dưới ghi những gì đã thử.
- Dự án lớn, chạy lặp lại, và cập nhật sau khi có phiên bản compiler mới. Trường hợp cuối sẽ kiểm tra mọi quy tắc trích dẫn code trong các mảng được cập nhật.
- Việc so sánh sau khi cập nhật với agent thật. Phần này có test của engine, và ước tính chi phí cập nhật chưa gồm nó.
- Khi tên file được giấu, `kb:ask` có thể bỏ sót một file đã đổi nếu còn một bản sao chưa đổi. `kb:update` vẫn tìm ra.
- Trang của mảng đã bị đưa ra khỏi kế hoạch vẫn hiện. `kb:update` nêu tên chúng, nhưng chưa có lệnh nào gỡ bỏ.
- Khi chỉ kiểu xuống dòng thay đổi, trang được giữ nguyên. Nếu một file khác của cùng mảng cũng đổi, các quy tắc của nó vẫn được kiểm tra lại.
- File được chuyển chỗ bị tính là xóa rồi thêm. Quy tắc của nó được kiểm tra lại dù nội dung không đổi.

## Test

Toàn bộ có 951 test; 176 bị bỏ qua vì chưa cấu hình compiler, Go, Poppler hoặc plugin đã lắp ráp, và không test nào thất bại. Năm file test cần plugin đã lắp ráp và compiler C# hoặc TypeScript được chạy riêng với các bản plugin lắp ráp từ code cuối cùng: 33 test, 2 bị bỏ qua, không test nào thất bại.

## Số phận của từng quy tắc cũ trong `curate`

| Quy tắc trong bản cũ | Quyết định |
| --- | --- |
| Hỏi người dùng file nào đã đổi; đăng ký từng file | Bỏ: engine so sánh mọi file của kế hoạch |
| Không đăng ký file mà không ai nêu tên | Đổi: file trong các thư mục đã duyệt được tự tìm, và người dùng duyệt nơi xếp chúng |
| Tự chạy `register-source`, `ingest-document`, `record-map`, `check-changes`, `carry-draft`, `propose-update`, `apply-update` và tự điền digest | Engine: `find-changes`, `start-update` và `publish-ready` |
| Ghi lại map sau khi code đổi | Engine từ chối đi tiếp nếu thiếu; skill chỉ cách làm |
| Đọc đoạn văn mới thêm dù không quy tắc nào bị ảnh hưởng; bắt đầu từ các quy tắc ở gần | Giữ trong hướng dẫn cho người viết |
| `--recheck` cho quy tắc không còn đúng | Giữ: `recheck.json` cho người viết, `--recheck` cho quy tắc mà con người nói là sai |
| Chỉ đổi quy tắc, độ phủ và khoảng trống bị ảnh hưởng | Engine |
| Giữ cả hai quy tắc và mâu thuẫn | Giữ, trong hướng dẫn cho người viết |
| Để ngỏ câu hỏi khi không có bằng chứng | Giữ: lần cập nhật thất bại giữ trang cũ kèm cảnh báo |
| Không tự duyệt bản sửa của mình | Giữ |
| Báo thiếu không làm đổi kiến thức chung | Giữ, trong `ask` và `update` |
| Không sửa snapshot hay bỏ qua digest | Gộp vào "khi một lệnh từ chối" |

## Bản phát hành 0.3.0

Gói là commit `c9c88e5` của nhánh `release/v0.3.0`, lắp ráp từ bản merge của pull request. Cả hai marketplace trỏ tới commit này.

| Kiểm tra | Kết quả |
| --- | --- |
| Gói trình biên dịch C# | Dựng lại từ mã nguồn hiện tại bằng .NET SDK 10.0.402. Cả 154 test cần trình biên dịch đều đạt; 17 test trong số đó dùng một bản dựng từ cùng mã nguồn nhưng không kèm runtime. |
| Gói Node và TypeScript | Hash giống bản 0.2.0 |
| Nội dung gói | Có engine, đủ bảy lệnh, phiên bản khớp nhau; không thấy file riêng tư hay đường dẫn máy |
| Cài từ GitHub trong hồ sơ sạch | Thành công trên Codex 0.179.0 và Claude Code 2.1.358 |
| `check-computer`, rồi `map` với lần tải thật, từ cả hai bản cài | Thành công trên một dự án C# giả lập; hai map giống nhau |
| `kb:about` và `kb:ask` trong Claude Code | Trả lời từ KB của lần thử, có liên kết tới quy tắc, và nói rõ KB không có điều mà câu hỏi nêu tên |

Danh sách tham chiếu biên dịch không nằm trong bản này, vì nó được lập cho các dự án thử và chưa được xem xét cho dự án khác. Khi thiếu danh sách, map của dự án C# chỉ có một phần ở chỗ máy không có gói NuGet cần thiết.
