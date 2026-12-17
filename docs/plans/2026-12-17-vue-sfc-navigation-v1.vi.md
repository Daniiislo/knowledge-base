# Triển khai điều hướng Vue SFC v1

[Bản tiếng Anh](2026-12-17-vue-sfc-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-vue-sfc-navigation-v1.vi.md).

1. Review độc lập hợp đồng bằng chứng. Viết fixture CLI đang đỏ cho tag component import, ứng viên trùng/không rõ và vùng cú pháp phải bỏ qua.
2. Thêm bộ đọc SFC theo byte với block ngoài cùng và rào chắn template lồng. Dùng parser đã duyệt để ghi nhận import, đăng ký local và tọa độ gốc, không thực thi script hay giữ giá trị không liên quan.
3. Chỉ nối đích hợp lệ trong inventory có sẵn. Tách bằng chứng import script khỏi cạnh template Vue; kiểm các dạng đăng ký hỗ trợ và đường dẫn chủ động không nối.
4. Chạy CLI lặp lại, test tập trung và toàn bộ regression, so từng byte định dạng cũ, đối chiếu Graphify 0.9.130 code-only trên cùng fixture. Kiểm điểm tag template/import script trên mã Vue 2 công khai đã chốt.
5. Review độc lập, sửa lỗi và ghi kết quả đo song ngữ trước commit local. Không push.

Tham khảo [đăng ký component và cách đặt tên Vue 2](https://v2.vuejs.org/v2/guide/components-registration.html).
