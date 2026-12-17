# Đồ thị điều hướng component Blazor v1

[Bản tiếng Anh](2026-12-17-blazor-navigation-v1.md) là bản chuẩn.

Đọc markup `.razor` được phép qua CLI source map. Giữ tọa độ byte gốc tính từ 1 của tag component, `@namespace` và namespace `@using`. Đích điều hướng là file component, không bịa dòng khai báo của class C# được sinh.

- Nối tag tường minh, phân biệt hoa thường trong markup ngoài code block tới đúng một file component được phép thuộc project gần nhất và duy nhất. Tên đơn phải thấy được qua namespace có bằng chứng hoặc using tường minh từ file hiện tại hay `_Imports.razor` tổ tiên thực tế. Tên đầy đủ phải trùng hoàn toàn, không đoán theo hậu tố. Phân biệt bằng chứng namespace trực tiếp, kế thừa và suy từ project. Không coi tag tên đơn là con trực tiếp của component khác như một component chắc chắn: đó có thể là tham số RenderFragment có tên.
- Chọn một `@namespace` literal của file, rồi namespace literal gần nhất trong imports cộng các thư mục tương đối, rồi namespace của SDK project cộng thư mục tương đối. Fallback quy ước là tên file project bỏ đuôi; nếu có RootNamespace thì phải là một literal duy nhất, không điều kiện. Không suy đoán khi namespace, using/alias, XML project hoặc marker xung đột, hoặc markup có điều kiện.
- Chỉ khi Blazor được quét, đọc tối đa 256 KiB của đúng marker `.csproj` đã được phép để lấy căn cứ namespace. Từ chối DTD/entity và override namespace chưa hỗ trợ. Không chạy MSBuild, tải import, restore package, mở ngoài phạm vi hoặc xuất nội dung manifest.
- Không diễn giải route, binding, event handler, code Razor có điều kiện hay đầu ra render. Bỏ qua comment, chuỗi và vùng markup thô; chưa đủ bằng chứng thì không nối. Giữ output `.cshtml` và các định dạng cũ.

Trước khi chốt: kiểm cạnh và tọa độ chính xác trên fixture/held-out, đối chiếu Graphify code-only, chạy CLI tĩnh trên mã công khai, kiểm lặp lại, regression đầy đủ và review độc lập.
