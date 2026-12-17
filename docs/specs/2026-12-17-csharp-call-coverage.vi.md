# Coverage callable và invocation C#

Trạng thái: Chủ sở hữu duyệt triển khai cục bộ ngày 2026-12-17. [Bản tiếng Anh có thẩm quyền](2026-12-17-csharp-call-coverage.md).
Mở rộng [thiết kế M2](2026-12-16-m2-source-map-design.md), tiếp nối [sửa resolution](../plans/2026-12-16-csharp-resolution-repair.md).

## Hành vi

Hỗ trợ cả bốn phần: bare call theo lexical scope; call có tham số và chọn overload duy nhất có bằng chứng; declaration local function có body/ownership riêng; conditional invocation (`receiver?.Method(...)`). Edge conditional chỉ là khả năng gọi tĩnh, không chứng minh thực thi hay runtime dispatch.

Bare name ưu tiên variable/delegate binding và local function đang visible, gồm gọi trước declaration và đệ quy. Chỉ tìm member enclosing type khi không bị shadow. Local function có ID, parent và visibility riêng; không rò qua sibling block. Local body capture binding ngoài đang visible; parameter/local bên trong shadow capture. Không gán call trong local function/lambda cho method ngoài. Body lambda vô danh vẫn là callable surface chưa hỗ trợ và phải được báo rõ.

Chọn overload từ static type duy nhất hoặc lexical scope đã chứng minh. Giữ toàn bộ candidate khi xét applicability; signature generic/chưa hỗ trợ không được biến mất để tạo vẻ duy nhất giả. Hỗ trợ parameter positional thông thường với literal hoặc biến có kiểu đã biết, exact built-in/project type và so sánh implicit numeric conversion an toàn. Overload không tham số được chọn theo signature. Case unknown, ambiguous, dynamic, generic substitution, optional/named/ref/params giữ unresolved nếu policy chưa chứng minh được target; giữ site và lý do. Không fallback chỉ theo tên khi source type chưa rõ.

Bare call và `this` có thể gọi private member trong declaring type; instance call ngoài cần chứng minh accessibility. Hỗ trợ bare static call trong type sở hữu. Static/instance mismatch, inherited/member-chain dispatch và base lookup chưa hỗ trợ không được nối đoán. Giữ các bảo vệ name/alias/type-parameter/foreach hiện có.

## Nghiệm thu

- Fixture C# tổng hợp compiler-clean bao phủ positive và negative ambiguity/shadowing. Assert đúng caller/target/site, không chỉ đếm edge.
- Local function có declaration và sở hữu call; test capture, forward call, recursion, nested local function và sibling block.
- Conditional call giữ marker trên site/edge; receiver chưa hỗ trợ vẫn được ghi nhận unresolved.
- Unresolved có reason; coverage matrix phân biệt resolved, observed unresolved và syntax chưa quan sát.
- Chạy full suite, một tester/reviewer độc lập, đối chiếu Graphify và Roslyn. Không coi kết quả upstream là oracle; không sao chép target sai được compiler xác nhận. Ghi version/hash input/raw output/giới hạn trong work record riêng.

## Ranh giới

Không thêm dependency, chạy project, dùng dữ liệu khách hàng, tích hợp host/release, tuyên bố performance, stage, commit hay publish. Assembly chung giữ trung lập; signature/binding thuộc C#. Giữ thay đổi không liên quan và declaration identity khi tên/thứ tự không đổi.
