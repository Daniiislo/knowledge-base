# Phạm vi hỗ trợ biên dịch C# và ngữ cảnh metapackage: kế hoạch triển khai

Bổ sung sửa siêu dữ liệu target: tái hiện mục compiler trong target được import và có điều kiện chưa xác định trước khi sửa `collect` trong `context_discovery.py`. Báo phần compiler có thể được target đóng góp bằng `build_target` / `unevaluated_target_items` và cảnh báo, không chạy target hoặc thêm đầu vào sinh mã. Giữ hành vi cho điều kiện chắc chắn sai và target chỉ chứa lệnh thực thi. Kiểm chứng nhóm test discovery/reference và một lần kiểm tra tổng hợp độc lập; không dùng lại định danh candidate đã đóng băng hoặc mô tả ngữ cảnh còn thiếu là khép kín. So sánh kiến trúc Graphify v0.9.130 trong spec liên kết vẫn áp dụng: KB báo phần thiếu trong ngữ cảnh compiler có giới hạn; không tuyên bố so sánh runtime hay sao chép mã upstream.

Bổ sung sửa package lá trực tiếp: tái hiện package DLL trực tiếp có package con/cháu đã khai báo phiên bản và có trong cache trước khi sửa `context_discovery.py`; đưa `.nuspec` qua cơ chế duyệt có giới hạn và tách theo project hiện có. Kiểm tra nối package con trong cache, giữ phiên bản khi thiếu package, từ chối metadata không nêu phiên bản và cô lập project không liên quan. Cập nhật test cũ vốn chủ ý bỏ metadata phiên bản của package lá trực tiếp: hợp đồng nay dùng ràng buộc đã được xác minh và khai báo, vẫn từ chối phiên bản không được nêu. Chạy nhóm test dependency/context/reference liên quan; giao thức helper không đổi, không cần build runtime mới. Giữ nguyên package candidate và benchmark cũ; đóng băng định danh engine kế tiếp trước nghiệm thu mới. [Bản tiếng Anh có thẩm quyền](2026-12-23-csharp-compilation-support.md).

**Đặc tả:** [Phạm vi hỗ trợ biên dịch C# và ngữ cảnh metapackage](../specs/2026-12-23-csharp-compilation-support.vi.md). [Bản tiếng Anh gốc (có giá trị chuẩn)](2026-12-23-csharp-compilation-support.md).

Trạng thái: kế hoạch triển khai cho một đợt khắc phục sản phẩm có giới hạn theo thẩm quyền hiện có của chủ sở hữu. Bảo toàn nguyên vẹn mọi lần chạy benchmark, bộ đáp án, ngưỡng chấm, gói baseline đã đóng băng và cơ chế cấp quyền mặc định hiện tại.

## Thứ tự triển khai và các bề mặt bị ảnh hưởng

1. **Giao thức và cô lập helper Roslyn (`tools/source_map/adapters/dotnet/csharp/compiler/Program.cs`, `roslyn.py`):**
   - Mở rộng `Request` với trường tùy chọn `support_files`, `ProjectInput` với trường tùy chọn `support_paths`, và `Response` với trường tùy chọn `support_file_count`.
   - Bắt buộc tách rời hoàn toàn giữa `files` và `support_files`, yêu cầu chế độ dự án khi có `support_files`, giữ đúng biên dịch/defines/usings/chuỗi tham chiếu theo từng dự án và bất biến đầu ra chính xác (`Response.Files` chỉ chứa `request.Files`).
   - Đánh dấu các lời gọi có khai báo đích chỉ nằm trong `supportTrees` là chưa phân giải với lý do `outside_output_scope` (không xuất đường dẫn, biểu tượng hay chẩn đoán của tệp hỗ trợ).
   - Đóng an toàn trong `_decode` khi có `support_files` nhưng `support_file_count` không khớp. Bổ sung hàm thăm dò năng lực `accepts_compilation_support(options)`.
2. **Pipeline trung lập ngôn ngữ và truy vết (`pipeline/inventory.py`, `pipeline/batch.py`, `pipeline/build.py`, `pipeline/provenance.py`, `__main__.py`, `adapters/dotnet/csharp/profile.py`):**
   - Bổ sung `list_support_paths` kiểm tra tệp thường do Git theo dõi, đường dẫn tương đối, `exclude`, và tách rời khỏi `--allow` xuất ra.
   - Mở rộng `BatchAdapter` với `extract_with_support` tùy chọn và `prepare_batches` với `support_paths` (đóng an toàn khi gặp symlink/junction, ngoài gốc kho, thiếu tệp, không phải UTF-8, quá kích thước hoặc adapter không hỗ trợ; giữ kiểm tra khớp chính xác đường dẫn đầu ra).
   - Mở rộng `build_graph` và lệnh CLI `build` với `--support-allow` tùy chọn (mặc định rỗng), băm trước/sau cho cả hai phạm vi, và truy vết không chứa đường dẫn tệp hỗ trợ (`compilation_support` chỉ gồm số đếm/mã băm + phạm vi/quyền sở hữu/mã băm hỗ trợ trong định danh adapter).
3. **Duyệt `.nuspec` metapackage và khớp dải phiên bản (`adapters/dotnet/csharp/package_references.py`, `context_discovery.py`):**
   - Hỗ trợ tùy chọn `metapackage: true` cùng `assets: []` trong `references.json` (vẫn từ chối `assets` rỗng ở pin thường), `declared_dependency_specs`, phân tích/so khớp dải phiên bản SemVer NuGet (`version_satisfies`), và liệt kê phiên bản đã lưu/xác minh.
   - Khi gói đã lưu trong bộ nhớ đệm được xác minh không có DLL biên dịch cho TFM của dự án, duyệt đệ quy phụ thuộc biên dịch trong `.nuspec` có phát hiện vòng lặp, giới hạn độ sâu/số nút, tôn trọng `PrivateAssets`/`ExcludeAssets`, chọn TFM, lan truyền `frameworkReference` và cô lập theo từng dự án. Không bao giờ đoán gói cha chưa có trong bộ nhớ đệm.
4. **Khám phá phạm vi hỗ trợ, đề xuất và báo cáo đầy đủ siêu dữ liệu (`adapters/dotnet/csharp/project_context.py`, `context_discovery.py`):**
   - Chấp nhận `support_paths` và `support_hashes` tùy chọn trong `ProjectContext` đã rà soát.
   - Mở rộng `discover_project_context` với `support_sources` và `tracked_sources` tùy chọn: gán tệp hỗ trợ đã phê duyệt về đúng dự án sở hữu (gồm cả dự án chỉ chứa tệp hỗ trợ được tham chiếu), băm nội dung tệp hỗ trợ kèm kiểm tra symlink/kích thước, đề xuất thư mục dự án hỗ trợ được Git theo dõi mà không đọc nội dung, hỗ trợ import hằng `GetPathOfFileAbove` cho `.props`/`.targets` cấp cha, và ghi nhận `omitted_metadata` rõ ràng.
5. **Kết nối `setup` runtime và hướng dẫn skill (`plugins/kb/runtime/{requirements.py,workflow.py}`, `plugins/kb/skills/setup/SKILL.md`, `tools/build_runtime_packages.py`):**
   - Thêm kiểm tra năng lực runtime `csharp_compilation_support` và chặn đóng an toàn khi yêu cầu tệp hỗ trợ trên helper cũ.
   - Nối `--support-allow`, băm tệp hỗ trợ vào mã phê duyệt và bước kiểm tra lại trước khi tạo bản đồ, cùng các trường kế hoạch có cấu trúc `support_proposals` / `omitted_metadata` / `compilation_support` trong `workflow.py`.
   - Cập nhật `plugins/kb/skills/setup/SKILL.md` để giải thích phạm vi hỗ trợ biên dịch theo ngôn ngữ sản phẩm và không yêu cầu người dùng tìm đường dẫn DLL.

## Rủi ro và ranh giới liên quan

- **Rò rỉ tệp hỗ trợ:** Mọi đường dẫn, tên tệp, tên biểu tượng, đoạn mã nguồn hay cảnh báo của tệp hỗ trợ lọt vào JSON đồ thị, bước nạp KB, snapshot hoặc đầu ra người đọc đều là lỗi chặn; được bảo vệ bằng kiểm thử khẳng định trực tiếp trên JSON đồ thị và xuất snapshot KB.
- **Hạ cấp hoặc mở rộng âm thầm:** Helper cũ bỏ qua `support_files`, hoặc bộ khám phá đọc tệp chưa theo dõi/chưa phê duyệt đều phải dừng đóng an toàn.
- **Bề mặt không chỉnh sửa:** Không sửa `tools/kb_evaluation/`, `plugins/kb/skills/ask/`, các snapshot đã xuất bản, các lần chạy/bộ đáp án benchmark đã đóng băng hoặc tệp nhị phân helper đã đóng băng.

## Kế hoạch kiểm chứng (đợt kiểm thử đỏ/xanh tập trung)

1. Viết kiểm thử tổng hợp thất bại trước (red) bao phủ:
   - Kiểu/phương thức mở rộng hỗ trợ bị thiếu làm gãy lời gọi trong phạm vi -> trong phạm vi, chỉ sửa được sau khi phê duyệt rõ ràng `--support-allow` (cả trong cùng dự án và liên dự án/chuỗi bắc cầu).
   - Đích chỉ nằm trong tệp hỗ trợ giữ trạng thái chưa phân giải (`outside_output_scope`) và không làm lộ bất kỳ đường dẫn/tên/nội dung hỗ trợ nào trong JSON đồ thị và gói xuất KB.
   - Vô hiệu hóa phê duyệt khi thay đổi byte hoặc đường dẫn tệp hỗ trợ; từ chối đường dẫn không được phép, ngoài gốc kho, bị loại trừ, symlink hoặc quá kích thước; giới hạn kích thước/số lượng và tương thích ngược mặc định rỗng; từ chối đóng an toàn helper cũ.
   - Lan truyền DLL lá đã lưu qua metapackage đúng dự án thực mà không rò sang dự án không liên quan, lan truyền `frameworkReference`, `PrivateAssets`/`ExcludeAssets`, phát hiện vòng lặp, từ chối phiên bản không tương thích, giới hạn độ sâu, và không đoán gói cha chưa có/đề xuất tải.
   - Import `.props` cấp cha theo `GetPathOfFileAbove` dạng hằng và báo cáo rõ `omitted_metadata`.
2. Build `RoslynHelper.dll` ngoại tuyến vào một thư mục mới thuộc sở hữu worker (không ghi đè helper đã đóng băng) và chạy ít nhất một bộ kiểm thử Roslyn thực tế xác minh liên kết liên dự án được sửa nhờ tệp hỗ trợ, không xuất đích hỗ trợ và từ chối giao thức trên helper cũ.
3. Chạy đợt kiểm thử đơn vị tập trung cho C#/setup/pipeline cùng kiểm tra khói `setup` cục bộ nếu khả thi. Để bước rà soát độc lập cho controller ở lượt kế tiếp; không gọi tự rà soát là độc lập và không tuyên bố đạt G1–G8 trên dự án thực tế.

## Làm rõ hợp đồng (sửa đổi sau rà soát, 2026-12-23)

- **Phê duyệt manifest hai pha:** `load_project_context(..., allowed_support_paths=None)` xác thực cấu trúc JSON, tách rời không phân biệt hoa thường và quyền sở hữu chính duy nhất giữa các dự án trước khi đối chiếu `support_paths` với danh sách tệp hỗ trợ được Git theo dõi đã phê duyệt; sai lệch bị từ chối đồng nhất trước khi mở hoặc băm bất kỳ tệp nào, và `ProjectContext.digest` luôn ràng buộc byte tệp hỗ trợ đã duyệt kể cả khi manifest bỏ qua `support_hashes`.
- **Định tuyến đa ngôn ngữ và giới hạn:** `build_graph` chỉ định tuyến `--support-allow` tới phần mở rộng của adapter có `extract_with_support` (giữ nguyên các tệp TS/TSX/JS/Vue liền kề không bị đọc làm tệp hỗ trợ); `hash_support_inputs` áp dụng giới hạn `4096` tệp / `2 MiB` mỗi tệp / `16 MiB` tổng cùng kiểm tra từ chối hardlink NTFS (`st_nlink == 1`) trước khi đọc; `explicit_adapter` kiểm tra khớp chính xác byte hỗ trợ truyền vào trình biên dịch với `support_hashes` đã duyệt trước khi gọi helper.
- **Siêu dữ liệu dự án, metapackage và tham chiếu dự án riêng tư:** `discover_project_context` tôn trọng `EnableDefaultCompileItems=false` / `EnableDefaultItems=false` và `<Compile Include/Remove>` cho tệp hỗ trợ (`linked_support_paths` cho liên kết chia sẻ có chủ đích), duyệt phụ thuộc biên dịch của gói lá đi qua metapackage đồng thời kiểm tra mọi ràng buộc phiên bản hình thoi, và phát `private_dependencies` cho tham chiếu dự án `PrivateAssets` (đã đối chiếu hành vi trực tiếp/bắc cầu trên .NET SDK `10.0.402`) với cơ chế đóng an toàn `private_dependency_count` / `csharp_private_dependencies`.
- **Lưu ý đóng gói:** Gói tự chứa ghép DLL cục bộ chỉ là thử nghiệm; vẫn cần một bản `dotnet publish` tự chứa sạch trước khi tạo ứng viên phát hành.
