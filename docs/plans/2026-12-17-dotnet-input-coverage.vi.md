# Kế hoạch mở rộng đầu vào cho repo .NET

[Bản tiếng Anh](2026-12-17-dotnet-input-coverage.md) là bản chuẩn.

Kế hoạch nối tiếp phần định vị TypeScript trong [mốc source map](../ROADMAP.vi.md). Đây là thứ tự triển khai, không phải danh sách đã làm xong. Mỗi định dạng cần có tiêu chí đã kiểm chứng và một commit local riêng trước khi bắt đầu triển khai định dạng kế tiếp. Chỉ gom các định dạng liên quan khi báo cáo riêng test và giới hạn của từng loại.

## Thứ tự và tiêu chí

| Gate | Định dạng và kết quả | Giới hạn |
| --- | --- | --- |
| 1 | JavaScript: nhận diện khai báo, nối module tĩnh và đích gọi được hỗ trợ, kiểm chứng trên code kiểu trình duyệt lẫn code dạng module. | Không chạy code, giả lập bundler hay đoán đích gọi động theo tên. |
| 2 | Web Forms: nối directive trong `.aspx`, `.ascx`, `.master` tới code-behind; nối event khai báo rõ và user control được đăng ký. | Không chạy ASP.NET, suy ra designer sinh tự động hay chọn handler chỉ theo tên. |
| 3 | MVC Razor (`.cshtml`): nối model khai báo rõ, partial/layout được hỗ trợ và tài nguyên local. Theo dõi Blazor (`.razor`) riêng; chỉ nối component có bằng chứng duy nhất trong phạm vi quét. | Razor không phải file C#; không giả lập tìm view khi build hay suy diễn component generic. |
| 4 | Vue (`.vue`): định vị các block được hỗ trợ, import trong script và tham chiếu component tường minh. Giữ vị trí gốc. | Không hiểu alias của bundler, render trình duyệt, đăng ký ngầm hay suy diễn event runtime. |
| 5 | JSON: nhận manifest cho phép như `package.json`, nối script khai báo hoặc tham chiếu local tĩnh, không lưu giá trị tùy ý. | Không chép toàn file, chạy script hay đưa giá trị cấu hình ứng dụng vào snapshot. |
| 6 | XML: đọc project reference rõ ràng từ `.csproj` và cấu trúc được duyệt của `web.config`; chỉ nối tới đường dẫn trong phạm vi quét. | Không chạy MSBuild, phân giải external entity, đọc connection string hay secret. |
| 7 | YAML: đọc file CI được cho phép; hiện job, quan hệ khai báo và script được gọi trực tiếp. | Không tải include từ xa, chạy pipeline, tính biểu thức hay lưu giá trị cấu hình tùy ý. |
| 8 | CSS: nối stylesheet được khai báo và import local; kiểm chứng lần từ view tới stylesheet được Git theo dõi. | Phân tích selector và style sau khi trình duyệt tính là phần riêng. |
| 9 | Bash và PowerShell: lập chỉ mục khai báo được hỗ trợ và tham chiếu script local tường minh trong `.sh`/`.bash` và `.ps1`; kiểm tra riêng từng shell. | Không chạy, dot-source hay expand script. Đường dẫn động giữ chưa phân giải. |
| 10 | Markdown: tạo chỉ mục tài liệu ổn định gồm heading, anchor và link local. Giữ riêng với đồ thị lời gọi và kiến thức đã duyệt. | Không làm theo chỉ dẫn trong tài liệu, không tuyên bố đã tổng hợp ngữ nghĩa quy tắc nghiệp vụ. |

Luồng đi qua nhiều định dạng cần có kiểm thử riêng. Ví dụ, URL HTTP tĩnh là bằng chứng về chỗ gửi request, chưa chứng minh action C# nào nhận nó. Chỉ nối khi route, HTTP method và ngữ cảnh project xác định duy nhất đích trong phạm vi được phép.

## Trước khi triển khai một gate

- Kiểm tra giao diện source map hiện tại, Git status và các quyết định đã chốt. Viết spec, plan của gate cùng bản tiếng Việt; có người độc lập rà quyết định trước khi code.
- Kiểm tra phiên bản hoặc commit Graphify cụ thể và extractor liên quan. Phân biệt dữ kiện cú pháp với quan hệ đã phân giải; ghi phần chưa hỗ trợ theo phiên bản. Không chép code hay thêm dependency chưa được duyệt.
- Chốt kỳ vọng trước khi sửa code: quan hệ đúng theo file, symbol và dòng; trường hợp mơ hồ, động, ngoài phạm vi hoặc file lỗi không được nối sai. Dùng fixture tự viết, không chạy đầu vào.

## Bằng chứng trước khi chốt mỗi gate

1. Chạy test tập trung rồi toàn bộ hồi quy. Không thiếu hoặc nối sai trong bộ kỳ vọng đã chốt, không có cạnh bị cấm; hai lượt build ra cùng kết quả. Nếu refactor, so sánh byte đầu ra tương đương trước/sau.
2. Chạy CLI trên phiên bản ghim của code thực tế công khai hoặc repo khác đã được phép, giới hạn phạm vi. Báo số file, skip/diagnostic, thời gian và các quan hệ đã đối chiếu kèm đích và dòng nguồn. Không đưa mã nguồn ngoài hoặc đầu ra vào repo sản phẩm.
3. Chạy Graphify code-only trên cùng fixture tự viết nếu so được. Nếu Graphify không hỗ trợ đầu vào, ghi rõ thay vì kết luận Graphify xử lý sai. Đối chiếu với code nguồn, không lấy kết quả Graphify làm đáp án.
4. Agent độc lập với người triển khai review diff và chạy test riêng. Sửa mọi lỗi chặn, chạy lại các gate liên quan và hồi quy. Ghi phần chưa phân giải và lý do.
5. Rà staged diff, tạo Conventional Commit đã được cho phép và kiểm tra repo sạch. Không push, publish snapshot hay chuyển dữ liệu nếu chưa được phép riêng. Không đánh dấu xong khi chưa kiểm chứng.

Các gate này kiểm tra qua CLI, chưa chứng minh plugin đã cài hoạt động. Java và Python tiếp sau đợt phủ .NET, không phải tính năng mà kế hoạch này tuyên bố đã có.
