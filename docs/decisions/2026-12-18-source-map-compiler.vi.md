# Adapter source map dùng compiler

Trạng thái: đã chốt cho C#. [Bản tiếng Anh](2026-12-18-source-map-compiler.md) là bản chuẩn.

## Quyết định

Git chọn đường dẫn được phép và đang theo dõi; tool đọc nội dung hiện tại
trên ổ đĩa. Adapter trả dữ kiện theo định dạng chung. Bộ dựng graph kiểm
tra đích, đặt ID ổn định và ghép node/cạnh. Logic riêng của tool phân tích
không nằm trong định dạng graph chung. Các loại file khác giữ reader hiện
tại cho đến khi có adapter compiler đã được kiểm chứng.

Với file C# độc lập, chỉ Roslyn phân tích. Roslyn phân tích nhóm file cùng đơn
vị biên dịch, dùng thư viện tham chiếu tin cậy và cấu hình cung cấp trực tiếp.
Tool không restore, build, chạy project, analyzer hay source generator.
Thiếu cấu hình thì dừng quét C#; đích mơ hồ, bên ngoài hoặc không đủ bằng
chứng giữ ở trạng thái chưa xác định. Cần cung cấp tham chiếu, global usings
và defines phù hợp. Graph không chứng minh đích gọi ở thời điểm chạy.

Razor và Web Forms có thể dùng dữ kiện compiler để nối markup với C#.
Blazor vẫn dùng grammar C# để xác định ranh giới code nhúng trong `.razor`,
không phải để phân tích file `.cs` độc lập.

## Phạm vi phân phối

Codex và Claude Code dùng chung skill `init` và runner. Bản thử Windows x64
dùng Python 3.14, Git, gói Roslyn tự chứa runtime và tham chiếu .NET 8 đã
duyệt. Không cần SDK cài riêng và không tải gói lúc quét. Hỗ trợ nền tảng
khác và nghiệm thu thao tác trên từng host là phần việc riêng. Chưa phát
hành public.

## Phạm vi đối chiếu

Graphify v0.9.130 (commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`) dùng
Tree-sitter để trích dữ kiện và logic riêng để phân giải đích. Xem
`graphify/extract.py` và `graphify/extractors/{engine,csharp}.py`. KB giữ
cách tách bước trích dữ kiện khỏi dựng graph, nhưng dùng compiler để xác
định đích C#. Đây là đối chiếu kiến trúc, không khẳng định ngang bằng về
tính năng hay số liệu.

[Source map acceptance checklist (VI)](2026-12-21-project-aware-source-map-acceptance.vi.md).
