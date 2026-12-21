# Tích hợp Vue SFC compiler

Trạng thái: bản thử local chọn tường minh. Giữ bộ đọc cũ cho đến khi bản thay thế qua đủ tiêu chí. [Bản tiếng Anh](2026-12-21-vue-compiler-integration.md)

Chỉ thay bộ đọc Vue tự viết khi compiler cải thiện điều hướng đã kiểm chứng và giữ các dữ kiện graph đang hỗ trợ. Adapter mỏng chỉ chuẩn hóa đầu ra, không thay compiler phân tích cú pháp.

- Dùng cấu hình compiler Vue 2 hoặc Vue 3 rõ ràng. Không đoán phiên bản từ cú pháp, chạy cấu hình của project, dùng gói nằm trong project hoặc tự fallback khi thiếu compiler đã chọn. Bản thử Vue 2 dùng compiler 2.6 đã ghim; chưa khẳng định hỗ trợ Vue 2.7.
- Pipeline chỉ cấp nội dung từ file Git được duyệt. Helper nhận nội dung, trả dữ kiện có giới hạn; không tự liệt kê project. Giữ ID, vị trí UTF-8 gốc, import và chẩn đoán hiện tại; chỉ nối component đủ căn cứ.
- Gói thử chỉ chép dependency của compiler Vue đã chọn, dùng chung Node và TypeScript với JS/TS. Init không chạy npm install, tải mạng, build hay chạy project.
- Trước khi bỏ bộ đọc cũ, đối chiếu các cạnh import và component đang hỗ trợ trên cùng phạm vi public theo commit và fixture. Kiểm thử qua runner đã đóng gói, các ca chưa nối và biên phạm vi, review độc lập và hồi quy ngoài Vue. Không coi số cạnh tăng là bằng chứng đúng.
- Ngoài phạm vi: phát hành, tự tải, tự nhận diện phiên bản Vue, đoán alias/barrel, chạy script và tuyên bố hỗ trợ compiler chưa thử.
