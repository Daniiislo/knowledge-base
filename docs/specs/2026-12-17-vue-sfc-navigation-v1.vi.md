# Đồ thị điều hướng Vue single-file component v1

[Bản tiếng Anh](2026-12-17-vue-sfc-navigation-v1.md) là bản chuẩn.

Đọc file `.vue` UTF-8 được phép qua CLI source map. Giữ dòng và cột byte gốc tính từ 1 của block SFC ngoài cùng, import script literal và tag component tĩnh trong template.

- Đọc ES import tương đối literal từ một script JS/TS nội tuyến thông thường bằng grammar Tree-sitter hiện có. Chỉ nối đường dẫn được phép và duy nhất. Tách cạnh import file khỏi cạnh dùng component trong template. Không suy alias package, nguồn remote, asset có query hay import động.
- Cạnh component cần khai báo trực tiếp trong Vue 2 `export default { components: { … } }`, nối qua default import tới đúng một file `.vue` được phép. Nhận Pascal/camel/kebab theo quy ước; không đoán thuần theo tên khi trùng đăng ký, spread/computed key hay factory động. Không nối tag HTML/SVG native và built-in vào component đăng ký.
- Đọc markup template lồng thông thường kể cả `v-if`/`v-for` literal: cạnh là tham chiếu source, không chứng minh gì về việc render. Comment, tag raw-text, interpolation, `v-pre`, `v-html`/`v-text`, subtree slot tường minh, và selector component động không được tạo cạnh nhầm. Không thực thi giá trị directive.
- Chưa nối từ `script setup`, macro, block trùng/ngoài hỗ trợ, external compiler source, đăng ký global hay cấu hình build. Giữ output định dạng trước. Chỉ xuất vị trí và bằng chứng, không xuất giá trị template hay thân script thô.

Gate yêu cầu test synthetic/held-out theo đích chính xác, CLI lặp lại giống từng byte và giữ output cũ, đối chiếu Graphify 0.9.130 trên cùng fixture, và kiểm cạnh trên mã Vue 2 công khai đã chốt. Không chạy script, không tích hợp bundler hay khẳng định plugin đã chạy.
