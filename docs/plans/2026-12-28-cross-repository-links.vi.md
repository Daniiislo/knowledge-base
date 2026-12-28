# Kế hoạch liên kết giữa các repo

Trạng thái: chủ dự án đã duyệt ngày 2026-12-28. Phần A đến phần C đã xong; phần D chưa bắt đầu. Kế hoạch này thực hiện [spec](../specs/2026-12-28-cross-repository-links.vi.md). [Bản tiếng Anh](2026-12-28-cross-repository-links.md) là bản chuẩn.

Mỗi phần kiểm tra được riêng và kết thúc bằng một diff để review.

| Phần | Nơi thay đổi | Xong khi |
| --- | --- | --- |
| A1. Yêu cầu trong map | `adapters/javascript/compiler/helper.cjs`, `adapter.py`, `models.py`, `pipeline/batch.py`, `pipeline/assemble.py` | Mọi trường hợp về dạng yêu cầu và hàm bọc đều đạt. |
| A2. Ghép | `tools/source_map/link.py`, `__main__.py` | Quy tắc ghép, kết quả, gợi ý và file không hợp lệ đều đạt, và tiêu chí chấp nhận 2 đến 6 có kết quả. |
| B. Trang xem | `view.py`, `view.html` | Một trang vẽ map đã ghép và đi theo yêu cầu sang repo khác. |
| C. Server tới server | `adapters/golang/compiler/requests.go`, `main.go`, `adapters/golang/adapter.py`, `pipeline/batch.py` | Các yêu cầu giữa hai server riêng tư được liên kết. |
| D. Các địa chỉ còn lại | Cả hai chương trình phụ của compiler | Địa chỉ truyền qua thuộc tính của component và route từ bảng được liên kết hoặc được báo lại. |

- Viết test không đạt trước. Test qua `build`, `link` và `query`.
- Giữ logic chỉ dùng một lần tại chỗ.
- Phần A cần các route của [source map cho Go](2026-12-27-go-source-map.vi.md), nên nó vào cùng lúc hoặc sau phần 3 của kế hoạch đó.

| Rủi ro | Cách xử lý |
| --- | --- |
| Yêu cầu bị liên kết sai route. | Chỉ liên kết khi có một kết quả rõ ràng. Nếu không thì liệt kê ứng viên. Kiểm tra bằng tay một mẫu ngẫu nhiên. |
| Địa chỉ trong mã nguồn trông cố định nhưng đổi lúc chạy. | Chỉ đi theo hằng. Biến có thể gán lại được tính là chưa biết. |
| Các map thuộc phiên bản khác nhau. | Giữ provenance của từng map và mô tả `no_route` là đầu mối. |
| Maintainer khai báo sai kết nối. | In số yêu cầu mà mỗi kết nối ghép được và gợi ý kết nối phù hợp hơn cho base chưa được kết nối. |

## Điểm dừng

- Đã đo trước khi thiết kế bằng một script dùng một lần: 211 trong 257 yêu cầu của một giao diện riêng tư khớp đúng một route của server, và 52 trong 74 ở cặp thứ hai. 16 trong 18 yêu cầu giữa hai server khớp sau khi thêm prefix nằm trong thiết lập.
- Test phần A: 25 test mới đạt trên macOS arm64 với Python 3.13, Node 22 và TypeScript 5.7. Làm hỏng bất kỳ quy tắc nào trong 29 quy tắc đều khiến ít nhất một test không đạt. Bộ test có sẵn, nay bật thêm các test TypeScript, cho cùng danh sách lỗi như `main`, và 69 test Go đều đạt.
- Phần A trên các dự án riêng tư: cả 30 yêu cầu được đọc bằng tay trước khi viết code đều có kết quả như dự kiến, và thêm 30 liên kết ngẫu nhiên đều đúng.

| Yêu cầu | Giao diện thứ nhất | Giao diện thứ hai |
| --- | ---: | ---: |
| Tìm thấy | 288 | 85 |
| Đã liên kết với một route | 247 | 64 |
| `dynamic_address` | 16 | 12 |
| `no_route` | 20 | 6 |
| `uncertain_route` | 1 | 3 |
| `not_connected` | 4 | 0 |

- 18 trong 20 yêu cầu không có route dùng các route mà server đăng ký từ một bảng. Hai yêu cầu còn lại và 6 yêu cầu của giao diện thứ hai không có route trong phiên bản server đã kiểm tra.
- Node, cạnh và lời gọi trong map của cả hai giao diện giống hệt `main`. Hai lần quét và hai lần ghép cho byte giống hệt. Khi chưa khai báo kết nối, gợi ý nêu đúng server cho từng giao diện.
- Phát hiện khi test: cây lời gọi rộng làm dừng lần quét, và ký tự vô hình trong base làm lần quét lỗi. Cả hai đã có test. 1.440 file nguồn bị làm hỏng ngẫu nhiên không làm dừng bộ đọc.
- Chưa chạy: Windows, Python 3.14, các phiên bản Node hoặc TypeScript khác, so sánh khi chạy với Graphify, và plugin đã cài.
- Test phần B: 4 test mới đạt, và bộ test có sẵn cho cùng danh sách lỗi như `main`.
- Phần B trên bốn repo riêng tư: một trang với 12.893 hàm, 20.186 lời gọi và 311 yêu cầu mở được không lỗi trên màn hình rộng và hẹp, nền sáng và tối. Trong 78 mạng, không ô nào đè lên nhau, và mạng chậm nhất mất 140 ms. Cả 273 yêu cầu trong các file đã kiểm tra đều được nêu đúng dưới dòng của nó. Chọn một yêu cầu thì mở route của nó, và nút Quay lại đưa về chỗ cũ.
- Hình của một repo đơn giữ nguyên mọi vị trí, màu và nhãn.
- Phát hiện khi xem trang: số dòng rời khỏi cột của nó khi cuộn ngang một dòng dài. Nay mọi dòng có cùng độ rộng.
- Chưa chạy cho phần B: trình duyệt khác, và kiểm tra các phần mới bằng bàn phím hoặc trình đọc màn hình.
- Test phần C: 9 test Go mới đạt với Go 1.26.0. Làm hỏng bất kỳ quy tắc nào trong 20 quy tắc đều khiến một test không đạt hoặc quá thời gian. 69 test Go trước đó đều đạt, và bộ test cho cùng danh sách lỗi như `main`.
- Phần C trên hai server riêng tư: map có đủ 45 yêu cầu đã được liệt kê bằng tay trước khi viết code, đúng cả method, base và địa chỉ. Map có thêm một yêu cầu đã đọc từ trước nhưng bị bỏ sót khỏi danh sách. Cả 18 yêu cầu từ server thứ nhất sang server thứ hai đều được liên kết, và cả 4 yêu cầu theo chiều ngược lại cũng vậy. Lệnh tự gợi ý được cả hai kết nối, gồm cả prefix.
- 14 và 5 yêu cầu của hai server có địa chỉ lấy từ cơ sở dữ liệu, link lưu trữ đã ký hoặc một hàm mà bộ đọc không đi theo. 5 yêu cầu đi tới dịch vụ nằm ngoài bốn repo.
- Node, cạnh và lời gọi trong map của hai server không đổi. Hai lần quét cho byte giống hệt. 1.080 file bị làm hỏng ngẫu nhiên không làm dừng chương trình phụ.
- Phát hiện khi test phần C: nút +N của kiểu mạng đã biến mất từ phần B. Nút đã trở lại, và 114 mạng của một repo đơn giống hệt trước phần B, kể cả các nút.
- Chưa chạy cho phần C: Windows, Python 3.14 và các phiên bản Go ngoài 1.26.
- Việc tiếp theo: chủ dự án xem diff của phần A đến phần C, sau đó làm phần D.
