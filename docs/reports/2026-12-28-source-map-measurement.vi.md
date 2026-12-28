# Đo source map

[Bản tiếng Anh](2026-12-28-source-map-measurement.md) là bản chuẩn. Đo ngày 2026-12-28 trên mã đang làm của nhánh `feat/go-routes`, gồm route, liên kết giữa các repo và các lệnh của plugin.

Báo cáo này đo độ đúng của map, tốc độ, việc một agent có dùng được các lệnh về map hay không, và số token agent cần khi có và không có map. Nó không đo câu trả lời từ knowledge base.

## Đã đo những gì

Bốn repo riêng tư của một dự án: hai giao diện viết bằng TypeScript (603 và 180 file) và hai server Goravel (705 và 176 file Go). Tên và mã nguồn được giữ riêng tư. Mỗi kết quả được so với một đáp án không lấy từ map.

## Độ đúng

| Dữ kiện trong map | Đáp án độc lập | Cần có | Tìm được | Sai |
| --- | --- | ---: | ---: | ---: |
| Lời gọi Go, server A | Kiểm tra kiểu đầy đủ với mọi package bên thứ ba | 12.190 | 12.186 (99,97%) | 0 |
| Lời gọi Go, server B | Như trên | 2.300 | 2.300 (100%) | 0 |
| Kiểu Go hiện thực interface, A và B | Như trên | 147 | 147 (100%) | 0 |
| Route, A và B | Một bộ đọc văn bản riêng, và 40 route đọc bằng tay | 428 | 428 (100%) | 0 |
| Lời gọi TypeScript, giao diện A | Thiết lập compiler và package của chính dự án | 8.176 | 8.167 (99,9%) | 0 |
| Lời gọi TypeScript, giao diện B | Như trên | 1.670 | 1.662 (99,5%) | 1 |
| Liên kết HTTP giữa bốn repo | Cách ghép thứ hai, dùng route của bộ đọc văn bản | 333 | 333 (100%) | 0 |

- Lời gọi TypeScript sai duy nhất đi qua một thuộc tính do hai hàm trong cùng một danh sách cung cấp. Map nêu một hàm, compiler nêu hàm kia.
- Map có nhiều hơn bộ đọc văn bản ba route. Chúng được viết trên hai dòng và đã được xác nhận trong mã nguồn.
- 17 route của server A được đăng ký từ một bảng. Map báo bốn dòng đó là `dynamic_route` và không nêu tên route nào.
- 26 yêu cầu không có route trong map. Cách ghép thứ hai cũng không tìm thấy route nào.
- Văn bản của hai giao diện có 333 chỗ gửi yêu cầu. Tất cả đều được ghi lại, tại chỗ hoặc tại nơi gọi hàm bọc, trừ một chỗ là mã mẫu nằm trong một đoạn văn bản.
- File OpenAPI của chính nhóm dự án liệt kê 75 thao tác của server A. 60 thao tác có trong map. 13 thao tác thuộc bảng nói trên. Hai thao tác có địa chỉ trong file khác với code.

### Các lời gọi TypeScript từng bị thiếu

Lần đo đầu tìm được 7.765 lời gọi (95,0%) của giao diện A và 1.461 (87,5%) của giao diện B. Hai quy tắc đã lấp gần hết phần thiếu mà vẫn không nạp package nào:

| Nguyên nhân | Thiếu trước đây, A | Thiếu trước đây, B | Quy tắc |
| --- | ---: | ---: | --- |
| Component có nội dung giữa hai thẻ. Khi thiếu kiểu của React, compiler báo lỗi kiểu ở đó. | 105 | 128 | Chỉ lỗi cú pháp mới làm một component bị bỏ ngỏ. |
| Hàm được `useCallback` của React giữ lại, kể cả khi đi qua object mà một hook trả về. Kiểu của nó không xác định được khi thiếu package. | 306 | 80 | Bộ đọc lần theo tên tới hàm đó qua các giá trị hằng, tối đa 8 bước. |
| Vẫn còn thiếu | 9 | 7 | |

- Trong 16 lời gọi còn lại, 6 là component do chương trình chọn từ dữ liệu, 6 dùng một hàm được `useMemo` giữ lại hoặc nằm trong giá trị có thể thay đổi, và 4 có lỗi kiểu ngay tại lời gọi. Chúng vẫn được để ngỏ là `unresolved`.
- Không liên kết nào của map trước bị mất, và lời gọi sai duy nhất vẫn là lời gọi cũ.
- Sau đó giao diện A nhận thêm 68 commit. Các quy tắc không được viết dựa trên phiên bản này. Map có 8.421 trong 8.430 lời gọi (99,9%) và không lời gọi nào sai. Cả 19 yêu cầu HTTP mới đều tới được route, và cách ghép thứ hai xác nhận mọi liên kết.
- Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`, đã được xem lại cho hai quy tắc này trong `graphify/extractors/engine.py`, `graphify/extractors/resolution.py` và `graphify/extract.py`. Nó cũng liên kết component từ thẻ mở và bỏ qua thẻ bắt đầu bằng chữ thường. Nó liên kết theo tên, và bỏ qua thẻ có dấu chấm như `<icons.Close>`. Bộ đọc này chỉ liên kết những gì compiler xác định được, gồm cả thẻ như vậy khi `icons` là một module. Tìm `useCallback` trong ba file không có kết quả nào. Đây là xem mã nguồn. Graphify chưa được chạy trên cùng dữ liệu mẫu.

### Kiểm tra các chỗ sửa

- Test mới bao phủ các quy tắc TypeScript và câu trả lời ngắn. Làm hỏng bất kỳ quy tắc nào trong 20 quy tắc đều khiến ít nhất một test không đạt.
- Toàn bộ bộ test có đúng 9 lỗi như `main`, còn 69 test Go và 25 test về yêu cầu HTTP đều đạt. Test của plugin cũng đạt trên Python 3.11.
- Hai lần quét của cả hai giao diện cho byte giống hệt. 1.224 file bị làm hỏng ngẫu nhiên trong 24 lần quét không làm dừng bộ đọc.

## Tốc độ và bộ nhớ

Apple M1 với 16 GB, macOS, Python 3.13, Node 22, Go 1.26. Lấy trung vị của ba lần chạy, mỗi lúc một lệnh. Giao diện A là phiên bản sau với 614 file.

| Bước | Thời gian | Trên `main` | Tiến trình Python | Kết quả |
| --- | ---: | ---: | ---: | ---: |
| Quét giao diện A, 614 file | 5,0 s | 5,0 s | 0,5 GB | 39 MB |
| Quét giao diện B, 180 file | 2,0 s | | 0,3 GB | 6 MB |
| Quét server A, 705 file | 10,3 s | 10,1 s | 0,3 GB | 37 MB |
| Quét server B, 176 file | 5,5 s | | 0,1 GB | 8 MB |
| Ghép bốn map | 1,7 s | | 0,5 GB | 98 MB |
| Tạo trang của bốn repo | 1,6 s | | 0,6 GB | 14 MB |
| `find`, `query` hoặc `walk` trong map đã ghép | 0,5 đến 0,9 s | | 0,4 GB | |

Trang với 12.893 hàm mở trong 0,6 s ở trình duyệt của ứng dụng desktop. Mạng chậm nhất trong 78 mạng mất 0,14 s.

### Dự án lớn hơn

Các bản sao của cùng một mã nguồn trong một repo cho thấy lần quét tăng ra sao:

| Kích thước | Giao diện A, số file | Thời gian | Bộ nhớ của compiler | Server A, số file | Thời gian |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 lần | 614 | 5 s | chưa đo | 705 | 10 s |
| 2 lần | 1.228 | 9 s | 0,8 GB | 1.412 | 15 s |
| 3 lần | 1.842 | 14 s | 1,0 GB | chưa đo | |
| 4 lần | 2.456 | 18 s | 1,3 GB | chưa đo | |
| 5 lần | 3.070 | 21 s | 1,5 GB | chưa đo | |

Trên `main`, compiler TypeScript được dùng tối đa 768 MB, và lần quét khoảng 1.800 file thất bại ở đó. Giới hạn nay là 3 GB. Trường hợp lớn nhất chứa 29,7 MB mã nguồn, gần với mức 32 MB mà một lần quét nhận cho mỗi ngôn ngữ, và dùng một nửa giới hạn mới. Giới hạn cho file Vue vẫn là 512 MB và chưa được đo.

### Agent phải đọc bao nhiêu

| Câu hỏi trong map đã ghép | Trước | Với `--brief` | Kèm dòng code |
| --- | ---: | ---: | ---: |
| Ai gọi và gọi tới đâu của một route | 47,1 kB | 0,6 kB | 0,7 kB |
| Tìm kiếm với 5 kết quả | 43,4 kB | 0,8 kB | |
| Lần theo một hàm qua ba tầng | 68,4 kB | 5,0 kB | 6,2 kB |

Mọi câu trả lời đều nêu cùng các node. Phần còn lại trước đây là danh sách mọi file bị bỏ qua, mọi chẩn đoán của map, và các ID dài.

## Một model khác dùng các lệnh

DeepSeek V4.1 Flash chạy trong opencode với ba repo mẫu nhỏ, map của chúng và nội dung các skill. Nó không thấy code riêng tư và chỉ chạy được lệnh của plugin cùng thao tác đọc file. Đáp án đã biết từ trước.

| Việc | Kết quả | Số lần gọi công cụ, lần đầu | Sau khi sửa |
| --- | --- | ---: | ---: |
| Màn hình nào đi tới một hàm cách hai server | Đúng | 30 | 15 |
| Code nào chạy sau một route, đi qua interface | Đúng | 20 | 13 |
| Có bỏ được một route không ai dùng không | Đúng, kèm cảnh báo rằng map không phải bằng chứng | 21 | 19 |
| Ghép ba map và liệt kê yêu cầu không có route | Đúng | 15 | 11 |
| Vẽ trang mà bỏ ra một repo | File đúng, giải thích sai về ba file bị ẩn; đúng sau khi sửa | 9 | 22 |
| Route và màn hình nào đi tới một hàm hiện thực | Đúng | chưa chạy | 10 |
| Tìm code từ một mô tả | Đúng | 10 | 16 |

Mỗi việc chạy một lần cho mỗi phiên bản, nên số lần gọi công cụ chỉ mang tính tham khảo. Các lần chạy dẫn tới những chỗ sửa sau:

- `walk` nhận cả tên chứ không chỉ ID, nên một lệnh thay được một chuỗi truy vấn.
- `walk --behind-interfaces` đi tiếp qua interface. Trước đó, model hỏi ngược chiều và tưởng rằng không có hàm hiện thực nào.
- Trang và bảng tổng kết phân biệt file đã đổi với file của repo được bỏ ra.

## Token khi có và không có map

Cùng một model trả lời cùng các câu hỏi về một framework Go công khai (goravel/framework v1.18.0, 498 file không tính test). Một agent có plugin và map, agent kia chỉ có đọc file và tìm văn bản. Cả hai đều đọc được toàn bộ code. Đáp án được ghi ra trước khi chạy và đã đối chiếu trong mã nguồn. Mỗi số là trung vị của các lần chạy. Tạo map mất 18 giây và không tốn token.

| Câu hỏi | Số lần chạy | Token, chỉ đọc code | Token, có map | Thay đổi | Số lần gọi công cụ | Câu trả lời đủ ý |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sửa một method lưu trữ thì ảnh hưởng tới đâu | 3 | 917.000 | 348.000 | -62% | 39 → 20 | 3/3 → 3/3 |
| Code phiên, đăng nhập và middleware nào đi tới một hàm phụ trợ | 3 | 432.000 | 225.000 | -48% | 22 → 12 | 3/3 → 3/3 |
| Những gì phụ thuộc vào một hàm phụ trợ, tới tận các service provider | 3 | 355.000 | 341.000 | -4% | 20 → 16 | 3/3 → 3/3 |
| Khi ứng dụng khởi động, code đi tới một hàm như thế nào | 3 | 526.000 | 1.095.000 | +108% | 30 → 30 | 3/3 → 3/3 |
| Method đăng nhập nào đi tới một method riêng | 6 | 532.000 | 339.000 | -36% | 28 → 17 | 6/6 → 6/6 |
| Sửa một hàm phụ trợ về file thì ảnh hưởng tới đâu | 6 | 571.000 | 545.000 | -5% | 28 → 25 | 4/6 → 6/6 |
| Code nào chạy sau khi đăng xuất | 6 | 467.000 | 341.000 | -27% | 27 → 15 | 6/6 → 6/6 |
| Khi ứng dụng chạy, điều gì khởi động bộ hẹn giờ dọn dẹp | 6 | 579.000 | 855.000 | +48% | 30 → 28 | 4/6 → 6/6 |
| **Cả tám câu** | 36 | 4.379.000 | 4.090.000 | -7% | 222 → 162 | 32/36 → 36/36 |

- **Xét chung, map không tiết kiệm token một cách rõ rệt.** Tổng các trung vị thấp hơn 7% và tổng các trung bình thấp hơn 3%. Các lần chạy của cùng một câu chênh nhau gấp đôi hoặc hơn, nên đây không phải khác biệt thật sự.
- **Kết quả tùy vào câu hỏi.** Với sáu câu hỏi về ai dùng một thứ, một thay đổi ảnh hưởng tới đâu hoặc một hàm đi tới đâu, tổng thấp hơn 35%. Với hai câu hỏi về cách ứng dụng khởi động, tổng cao hơn 76%: map đưa ra chuỗi lời gọi trong một câu trả lời, rồi agent vẫn phải đọc xem các phần được đăng ký ra sao. Cách chia nhóm này được làm sau khi có kết quả.
- **Câu trả lời khi có map đủ ý thường xuyên hơn.** Khi không có map, hai câu trả lời bỏ sót việc bước mở phiên cũng bị ảnh hưởng, và hai câu bỏ sót việc một request có thể khởi động bộ hẹn giờ. Đủ ý nghĩa là mọi hàm hoặc file cần có đều được nêu. Ở cả hai nhóm, ít nhất 98% số dòng được trích có thật và là dòng code.
- Khoảng 90% tổng số token là phần văn bản cũ mà model đọc lại từ bộ nhớ đệm ở mỗi bước. Khi có map, phần đầu vào mới thấp hơn 17% và phần đầu ra cao hơn 15%. Chi phí thực tế tùy vào giá của model.
- Khi có map, một lần chạy lâu hơn: trung vị của một câu hỏi trung bình là 75 giây thay vì 58 giây.
- Bốn câu cuối cũng được dùng để cải thiện các lệnh, bốn câu đầu thì không. Với phiên bản đầu của các lệnh, tổng các trung vị của bốn câu cuối là 2.815.000 token (ba lần chạy mỗi câu); nay là 2.080.000. Ba thay đổi đến từ các lần chạy đó: mỗi bước hiện dòng code của nó, mọi tên được in ra đều dùng được cho lần tìm tiếp theo, và lệnh nhận cả tên đứng trước thư mục của một repo đơn lẻ.

Giới hạn: một model, một dự án Go công khai cỡ vừa, tám câu hỏi. Dự án lớn hơn, nhiều repo hoặc model khác có thể cho kết quả khác.

## Chưa đo

- C#, Vue, Razor và script. Các báo cáo trước đã đo C# trên một repo công khai.
- Windows, Python 3.14, và bản phát hành đã cài trong Codex hoặc Claude Code.
- Token với dự án TypeScript, với map đã ghép, và với model khác.
