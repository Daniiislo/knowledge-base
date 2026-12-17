# Kết quả kiểm định điều hướng Web Forms v1

[Bản tiếng Anh](2026-12-17-webforms-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-webforms-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-webforms-navigation-v1.vi.md)

## Kiểm định CLI với fixture và tương thích ngược

Đạt hai test tập trung. [Fixture CLI](../../tests/test_webforms_navigation.py) có 12 file markup thuộc cả ba định dạng, nối đúng cả 15 liên kết mong đợi và ghi 22 tham chiếu chưa phân giải. Không có cạnh markup thừa. Hai lượt build cho output giống từng byte. Một directive cố tình cắt ngang tạo đúng chẩn đoán markup chưa đóng. Fixture kiểm vị trí byte gốc có BOM/CRLF, giới hạn inventory và app root lồng nhau, ca âm signature và overload, đăng ký trùng, giá trị không an toàn, cùng ranh giới template inert, comment, CDATA và ASP lồng nhau.

Đối chiếu mã nguồn với commit trước thay đổi `41e42e6` cho graph giống từng byte trên bộ fixture C#/JS/TS (SHA-256 `56cde6d1041346d867bc28477ad13e737c4f95aeb7bd9e3111c38e4826e83277`). Adapter Web Forms không đổi bộ đọc và resolver C#.

## Đối chiếu Graphify

Đã xem [định dạng Graphify](https://docs.graphify.com/open-source/features/languages), rồi chạy Graphify **0.9.130** local bằng `extract --code-only --no-cluster` trên cùng fixture. Graphify báo cả 12 file Web Forms ngoài định dạng hỗ trợ; không sinh node hay cạnh Web Forms. C# và JavaScript lân cận được trích xuất riêng; Graphify nhận diện cả manifest project, còn gate này chỉ dùng tên manifest làm marker và không đọc nội dung. Đây là kết quả về định dạng trên phiên bản cụ thể, không phải xếp hạng chất lượng graph tổng quát.

## Mã thật công khai

Chạy cùng CLI trên đúng các đường dẫn đã duyệt trong [mã mẫu Wingtip Toys công khai](https://github.com/CoreForms/WingtipToys-Demo/tree/3acf5d406cd6f0b31d7d80bb7d17b802dd6034cc/CSharp/WingtipToys). Đã đọc năm file markup và năm file code-behind C#. Manifest project chỉ dùng tên file. Có 17 cạnh markup và cả bảy liên kết kiểm theo source đều đúng, gồm `AdminPage.aspx` → đúng class C#, handler nút thêm/xóa, master page và đường dẫn đăng ký control. Không chạy build, framework hay dependency, không đọc cấu hình ứng dụng. Ba chẩn đoán C# có sẵn trước gate này.

## Review độc lập

Lượt regression cuối đạt **97/97** test trong 25,796 giây. Review độc lập kết luận đạt cho phạm vi CLI đã nêu.

Review độc lập kiểm đúng 11/11 liên kết giả lập trên 17 đường dẫn, 5/5 liên kết mã thật trong phạm vi chín đường dẫn Wingtip, và đạt 12 ca kiểm tra bổ sung (ba ca dương, chín ca âm). Đã kiểm cột byte gốc có BOM, comment, script thô, CDATA và kiểu khai báo ngoài hỗ trợ trong template lồng nhau. Các lượt kiểm của root và reviewer dùng phạm vi đầu vào khác nhau.

## Giới hạn

Đây là điều hướng theo khai báo, không render ASP.NET, chạy MSBuild, xác thực delegate hay sinh designer. Handler cần đúng class sở hữu và đúng dạng method khai báo trong phạm vi hỗ trợ; chưa nối method kế thừa, overload hoặc sự kiện tự đăng ký bởi framework. Đường dẫn tài nguyên tương đối từ master/control cần ngữ cảnh trang render; root thiếu hoặc mơ hồ vẫn không nối. Chưa kiểm thử tích hợp trên host plugin.
