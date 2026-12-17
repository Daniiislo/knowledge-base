# Sửa resolution C# và contract extraction dùng chung

Trạng thái: Đã hoàn thành triển khai và kiểm chứng cục bộ ngày 2026-12-16; chưa commit hay publish. [Bản tiếng Anh có thẩm quyền](2026-12-16-csharp-resolution-repair.md).

Phạm vi theo [thiết kế M2](../specs/2026-12-16-m2-source-map-design.md): sửa qualified name tương đối/alias, shadowing của foreach, ưu tiên nested type và shadowing của generic parameter; thêm contract file-facts có tên và dispatch resolver theo ngôn ngữ. Giữ identity, trường JSON và giới hạn resolve thận trọng hiện có. Không thêm dependency, commit, publish, đóng gói release hay tính năng ngôn ngữ mới.

## Thứ tự và tiêu chí nghiệm thu

1. Thêm regression test thất bại với file tổng hợp được Git track cho năm trường hợp đã xác nhận và hai đối chứng global/unshadowed. Trường hợp hỗ trợ phải nối đúng; trường hợp chưa hỗ trợ giữ evidence và không nối sai. Kiểm tra phạm vi biến trước/trong/sau foreach và generic shadowing trong khai báo caller.
2. Sửa binding và lookup C#. `global::` là tuyệt đối; prefix tương đối và enclosing type ưu tiên trước import. Alias/binding chưa rõ và generic parameter chặn fallback không liên quan. Dùng chung chính sách lookup giữa type và call, không mở rộng đại trà short-call support.
3. Thêm `FileFacts`/`ResolvedFile` vào module model trung lập. Adapter cung cấp declaration, metadata, structural edge, namespace và call site. C# sở hữu using/binding/await/partial facts và resolution riêng. Registry nhỏ chọn extractor và chạy language pass sau khi thu thập; TypeScript dùng cùng contract mà không tạo cấu trúc C# rỗng.
4. Chạy regression tập trung và toàn bộ unittest. Một tester/reviewer độc lập kiểm tra cả batch; controller kiểm tra thay đổi cuối và ghi evidence/giới hạn tại đây.

## Nguồn tham chiếu và ranh giới

Graphify: `Graphify-Labs/graphify` commit `27692ddcecec0e183315329e8f418a7c1ff62244`. Đã đọc `extractors/models.py` (`LanguageConfig`), `resolver_registry.py` (language pass có thứ tự), `extractors/csharp.py` (`CsharpNameResolver`, lexical/qualified lookup), `tests/test_csharp_foreach_loop_variable.py`. Theo cách tách extraction chung khỏi resolution riêng, tự triển khai độc lập. Giữ traversal AST chung bên ngoài language extractor theo quy ước repo. Đây là đối chiếu source, chưa chạy so sánh runtime Graphify.

## Checkpoint

- Đã duyệt: sửa bốn nhóm lỗi và contract chung; giữ unresolved evidence khi semantics chưa hỗ trợ.
- Quyết định: sửa tại working tree hiện tại vì implementation được review đang untracked và chủ sở hữu đã duyệt; giữ file không liên quan, không tạo worktree hay commit.
- Phụ thuộc interface: metadata lexical của C# phải được contract trung lập giữ nguyên; metadata theo declaration index rồi gắn đúng graph ID.
- Baseline: suite trước đó 36/36 pass; bảy probe review có năm cạnh sai. Compiler semantic check độc lập xác nhận đủ bảy target kỳ vọng.
- Triển khai: đã sửa bốn nhóm lỗi và tách contract `FileFacts`/`ResolvedFile`. Assembly và file reader dùng chung không diễn giải trạng thái resolver C#. Registry và đầu vào riêng C# tránh trùng tên xuyên ngôn ngữ.
- Evidence: regression scope mới thất bại với target sai trước khi sửa rồi pass. Kiểm tra độc lập phát hiện foreach deconstruction vẫn fallback field; đã thêm test thất bại rồi sửa binding đơn giản, khai báo kiểu rõ và deconstruction lồng nhau. Controller bổ sung test thất bại cho generic nested arity và awaited generic return rồi sửa. Compiler semantic check xác nhận kỳ vọng ưu tiên nested generic/non-generic.
- Kiểm chứng cuối: `.venv/Scripts/python.exe -m unittest discover -s tests -q` pass 49 test, gồm 13 test bổ sung và các subcase. Bảy probe tổng hợp ban đầu không còn cạnh sai; alias, foreach và generic chưa hỗ trợ giữ unresolved cùng call-site evidence. `git diff --check` pass cho thay đổi tracked, không bao phủ implementation untracked.
- Kết quả độc lập: probe dùng repo Git tạm thật xác nhận global qualification, lexical prefix blocking, ranh giới foreach, awaited generic safety và phân tách C#/TypeScript. Sau sửa deconstruction, probe explicit/nested deconstruction và ưu tiên generic nested type đều pass. Controller đã kiểm tra source/test cuối; không còn blocker được xác định trong batch này.
- Đối chiếu Graphify: bám cách tách cấu hình ngôn ngữ, extraction record trung lập, language pass sau collection và bảo vệ lexical shadowing. Chủ động giữ allowlist cục bộ, identity JSON riêng, unresolved cho alias/element/generic chưa rõ và traversal ngoài extractor. Chưa kiểm chứng hoặc hoãn paired upstream execution, toàn bộ semantics C#, source snapshot provenance và host đã cài; không tuyên bố cải thiện hiệu năng.
- Tiếp theo: chủ sở hữu review thay đổi cục bộ. Không cài dependency, stage, commit, push hay publish.
