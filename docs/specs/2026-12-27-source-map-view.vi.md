# Trang xem source map

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. [Bản tiếng Anh](2026-12-27-source-map-view.md) là bản chuẩn.

Spec này theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) và [quyết định về bố cục](../decisions/2026-12-18-source-map-layout.vi.md).

## Vấn đề và khả năng cho người dùng cuối

Source map là một file JSON lớn. `query`, `find` và `walk` in ra từng phần cho agent đọc. Người dùng không nhìn được code nối với nhau ra sao, cũng khó biết map có đúng không.

**Khả năng cho người dùng cuối:** người bảo trì mở một trang ở máy mình, thấy mọi hàm có trong map, lần theo lời gọi qua nhiều tầng và đọc đúng dòng tạo ra từng lời gọi. Trang dùng được cho mọi ngôn ngữ mà source map phân giải được lời gọi, và phần tạo trang không có code riêng cho ngôn ngữ nào.

Trang chỉ hiển thị map. Nó không giải thích quy tắc và không phải bằng chứng cho quy tắc.

## Hợp đồng giữa các phần

| | Hợp đồng |
| --- | --- |
| Đầu vào | Một map do `build` tạo ra, và repo mà map đó mô tả. |
| Đầu ra | Một file HTML mới, không cần mạng và không cần máy chủ. |
| Lệnh | `view --graph MAP --repo ROOT --output PAGE [--exclude PATTERN]... [--language en\|vi]`. Map đã ghép nhận một `--repo NAME=ROOT` cho mỗi repo; xem [liên kết giữa các repo](2026-12-28-cross-repository-links.vi.md#trang-cho-map-đã-ghép). |
| Không đổi | Định dạng map, mọi adapter và các lệnh hiện có. |

## Hành vi

### Trang vẽ những gì

- Vẽ mỗi hàm, method và constructor có tên, cùng mọi khai báo khác có gọi hoặc được gọi, chẳng hạn property của C# hoặc biến gọi được. Thành viên được ghi kèm nơi sở hữu, ví dụ `Order.Pay`.
- Lời gọi nằm ngoài mọi hàm được vẽ dưới tên file.
- Vẽ `implements` giữa hai method khi map có quan hệ này. Đánh dấu method của interface.
- Đếm số lời gọi mà map không phân giải được, và hiện số đó ở hàm hoặc file tạo ra chúng. Không vẽ đường nối cho chúng.
- Hàm tự gọi chính nó xuất hiện ở cả phần gọi tới và phần được gọi của nó.
- Bỏ các file khớp với `--exclude`, ví dụ `*_test.go`.

Lời gọi bên trong một hàm không tên, chẳng hạn hàm xử lý khi bấm nút, thuộc về hàm có tên gần nhất bao quanh nó. Map không ghi hàm bao quanh, nên phần tạo trang tìm nó theo thụt lề. Trong một repo TypeScript riêng tư, 3.501 trên 8.629 lời gọi bắt đầu từ hàm không tên. Quy tắc này khớp với cây cú pháp ở 3.458 lời gọi. Dòng của lời gọi thì luôn chính xác.

### Ba kiểu xem

- **Toàn bộ:** mỗi chấm là một hàm, gom theo file và thư mục. Màu thể hiện tối đa sáu nhóm thư mục, do trang tự suy ra từ đường dẫn.
- **Mạng:** một, hai hoặc ba tầng lời gọi đi từ một hàm hoặc đi tới nó. Đi tới code đứng sau interface không tính là một tầng.
- **Danh sách:** các hàm gọi và được gọi trực tiếp, theo thứ tự trong mã nguồn.

Khi ô tìm kiếm trống, trang gợi ý các hàm gọi nhiều hàm khác nhất, vì những hàm được gọi nhiều nhất thường là hàm phụ nhỏ. Cả ba kiểu dùng chung ô tìm kiếm và khung code. Khung code mở file tại vị trí của hàm, đánh dấu các dòng tạo ra lời gọi đang chọn, và nối mỗi lời gọi đã phân giải tới đích của nó.

### Nội dung mã nguồn

- Chỉ hiện nội dung một file khi các byte của nó khớp với mã băm trong map. Nếu không khớp, vẫn vẽ hàm nhưng không kèm code, và báo số file đã đổi. Vị trí từ phiên bản cũ sẽ đánh dấu sai dòng.
- Chỉ đọc các đường dẫn có trong map. Từ chối liên kết và đường dẫn đi ra ngoài repo.

## Giới hạn an toàn

- Trang chứa mã nguồn riêng tư. Từ chối ghi vào bên trong repo, và không bao giờ ghi đè file có sẵn. Ngoại lệ duy nhất là `docs/kb/code-map.html`, được duyệt cùng [một thư mục cho KB](2026-12-27-whole-repository-kb.vi.md#4-để-mọi-thứ-trong-một-thư-mục): chỉ ghi khi Git đã theo dõi mọi file có trên trang và nội dung được trích đã được commit trong `HEAD` (chấp nhận khác biệt CRLF/LF khi checkout), trang mới thay trang cũ, và có liên kết tới "Kiểm tra KB" bên cạnh. Tên của trang là "Bản đồ code".
- Chỉ coi mã nguồn và tên là văn bản. Trang chặn mọi yêu cầu mạng bằng chính sách bảo mật nội dung.
- Phần tạo trang không bao giờ chạy code được xem hay công cụ của nó.
- Cùng map, mã nguồn và tùy chọn thì tạo ra cùng một chuỗi byte.

## Các phương án đã cân nhắc

| Phương án | Kết quả |
| --- | --- |
| **Một trang dựng từ định dạng map dùng chung** | Được chọn. Mọi adapter đều đã trả về cùng loại bản ghi. |
| Ghi thêm điểm kết thúc của mỗi hàm trong từng adapter | Có ranh giới hàm chính xác, nhưng phải sửa bốn adapter và định dạng map. Hiện cả file tại đúng dòng thì không cần những thay đổi đó. |
| Một máy chủ web ở máy cục bộ | Nạp được dự án lớn theo từng phần. Thêm một tiến trình và một cổng, chưa cần ở kích thước hiện tại. |

## Đối chiếu Graphify

Đã đọc mã nguồn Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`: `graphify/exporters/html.py`. Đây là đọc mã nguồn, không phải so sánh khi chạy.

| Chủ đề | Graphify | Thiết kế này |
| --- | --- | --- |
| Một trang HTML chứa sẵn dữ liệu graph | Có | Giống |
| Tìm kiếm, và khung thông tin của node đang chọn | Có | Giống |
| Thư viện vẽ | vis-network từ một CDN công khai, có kiểm tra toàn vẹn | Không dùng; trang không gửi yêu cầu nào |
| Graph lớn | Dùng canvas hoặc gom nhóm khi trên 5.000 node | Kiểu xem toàn bộ luôn dùng canvas |
| Cách gom nhóm | Cộng đồng do thuật toán phát hiện | File và thư mục, người đọc tìm lại được trong repo |
| Vị trí | Mô phỏng vật lý cho các node | Vòng tròn cố định theo thư mục và file; cùng map cho cùng hình |
| Mã nguồn | Chỉ có tên file | File tại đúng dòng gọi |

## Tiêu chí chấp nhận

1. Map từ bộ đọc TypeScript có sẵn và map có các loại khai báo của C# đều tạo ra trang với đúng tên, lời gọi và vị trí.
2. Mọi vị trí lời gọi được đánh dấu trên trang đều đúng là tên được gọi trong mã nguồn, kể cả sau ký tự ngoài ASCII.
3. File đã đổi, file bị thiếu, liên kết và đường dẫn ngoài repo không bao giờ xuất hiện trên trang.
4. Mã nguồn không thể thêm thẻ HTML hay gửi yêu cầu mạng.
5. Với một repo Go và một repo TypeScript riêng tư, trang mở không lỗi ở cả ba kiểu xem, và số lời gọi bằng số trong map.
6. Bộ test có sẵn cho cùng kết quả như trước.

## Những gì phần việc này không chứng minh

- C# với một lần quét Roslyn thật. Ca C# dùng dữ kiện giả, vì chương trình phụ Roslyn chỉ được đóng gói cho Windows x64.
- `implements` cho C# và TypeScript. Adapter của chúng chưa ghi quan hệ này giữa các method.
- Các ngôn ngữ chưa có adapter, như Java, Python và PHP.
- Liên kết chỉ giữa các file, như import của CSS hoặc Markdown.
- Dùng từ plugin đã cài. Lệnh chạy từ repo này; phần chạy của plugin chưa có lệnh đó.
