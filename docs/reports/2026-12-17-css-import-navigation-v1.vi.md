# Báo cáo kiểm chứng CSS @import

Đây là phần điều hướng tĩnh, không phải bộ kiểm tra toàn bộ CSS hay trình cascade. Tool chỉ đọc các import tương đối tĩnh ở phần đầu stylesheet UTF-8 được phép, tối đa 256 KiB. Tọa độ tính theo byte gốc kể cả BOM; điều kiện chỉ đánh dấu, không lưu biểu thức. Không chạy stylesheet, PostCSS hay trình tiền xử lý, không dò URL asset.

## Kết quả đo

- Fixture graph tám đường dẫn cho bốn cạnh @import đúng vị trí, gồm đường dẫn tương đối lên thư mục cha và hai import có điều kiện. Bốn test tập trung kiểm tra comment, URL không ngoặc nháy, BOM với tiếng Việt, import hỏng/lồng/đến muộn, tập khoảng trắng riêng của CSS, tên layer dành riêng và layer default hợp lệ.
- Graphify 0.9.130 ở chế độ code-only trên cùng tám đường dẫn nhận bảy file CSS là code và bỏ qua SCSS nhưng không sinh nút hoặc cạnh. KB sinh tám nút file và bốn cạnh stylesheet. Đây là so sánh trên cùng fixture, không phải kết luận về mọi tính năng CSS của Graphify.
- [Các file CSS công khai của postcss/postcss-import tại 65c45d5](https://github.com/postcss/postcss-import/tree/65c45d58e9fd19728517c3bbe421badef2345631/test/fixtures): sáu liên kết đúng trên tám file được phép. resolve-from.css dòng 1/2 nối foo.css và foo-recursive.css; foo-recursive.css dòng 1 nối bar.css; media-query-screen.css dòng 1 nối có điều kiện tới foo.css; layer.css dòng 1 nối layer-level-2.css, rồi layer-level-2.css dòng 1 nối layer-level-3.css. Hai lượt dựng graph giống từng byte, không bị bỏ qua hay chẩn đoán; không chạy PostCSS.
- Link stylesheet từ _Layout.cshtml của eShop tại dòng 9 cột byte 32 giữ nguyên ID app.css. Graph trước đó giống nhau khi chỉ loại khác biệt chủ đích là app.css được nhận diện và không còn bị bỏ qua (SHA-256 đối chiếu c33e35dd9bea1b26efc150d13452c5a70eb3e076e4c0035964c1c3fb38d4b8de).

- Review độc lập cuối xác nhận năm liên kết fixture riêng, năm điểm nguồn PostCSS cố định phiên bản và liên kết eShop, đạt 25 ca kiểm tra biên. Không thực thi stylesheet.

- Regression cuối: 119/119 trong 53,652 giây, gồm bốn test CSS tập trung.
