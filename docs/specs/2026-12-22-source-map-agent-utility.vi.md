# Đóng góp của source map cho hỏi đáp KB có bằng chứng

Trạng thái: chủ sở hữu đã duyệt thiết kế và plan implementation ngày 2026-12-22. Đối chiếu kiến trúc ngày 2026-12-22. Bản này thay đề xuất chỉ xét điều hướng trong cùng file; tám task điều hướng và quy trình 36 phiên trước không phải nghiệm thu cho bản này. Tiến độ triển khai local được ghi ở checkpoint của plan; chưa có tuyên bố khảo sát target, benchmark hoặc nghiệm thu host.

[Bản tiếng Anh có thẩm quyền](2026-12-22-source-map-agent-utility.md).

## Thẩm quyền, mục đích và quyết định

Theo [kiến trúc sản phẩm chuẩn](../PRODUCT_DESIGN.md), [quyết định build/access](../decisions/2026-12-16-kb-build-storage-and-access.md), [business-rule builder](../decisions/2026-12-17-kb-business-rule-builder.md) và [roadmap](../ROADMAP.md). Giữ [bố cục adapter](../decisions/2026-12-18-source-map-layout.md) và [ranh giới compiler C#](../decisions/2026-12-18-source-map-compiler.md) đã chấp nhận.

Kết quả cho người dùng cuối là agent phiên mới trả lời đúng câu hỏi hành vi dự án đã được cover từ page KB đã review, không đọc lại codebase. Knowledge phải kết hợp code, test, cấu hình và tài liệu được phép khi liên quan. Map giúp builder tìm implementation và dependency, không thay phân tích hành vi hoặc bằng chứng tài liệu. Ask truy xuất knowledge đã review; curator đề xuất sửa qua review khi bằng chứng đổi.

Chủ sở hữu đã chọn cải thiện theo task thay vì graph trước hoặc retrieval trước. Graph trước có thể bỏ qua hiệu quả phía sau; retrieval trước có thể chỉ làm facts thiếu dễ truy cập hơn. Đề xuất này làm lát cắt capability hoàn chỉnh nhỏ nhất, chẩn đoán lỗi tại inventory/context, binding, tìm bằng chứng, tổng hợp, truy xuất hoặc freshness trước khi sửa khâu đó. Không thay kiến trúc sản phẩm hoặc cho phép làm mọi milestone cùng lúc.

Quan sát hiện tại: CLI query tên symbol chính xác và trả cạnh liền kề; init đã cài tạo graph; plugin chưa có ask. Các quan sát giải thích nhu cầu lát cắt, chưa chứng minh nguyên nhân hoặc biện minh thay toàn bộ adapter.

## Phạm vi pilot đề xuất

Một capability chính và một capability holdout thuộc ứng dụng public thật khác. Giữ C# là stack phân tích code ban đầu, khoảng 30–100 file production mỗi capability, với test/cấu hình được cho phép riêng. Capability là hành động có điều kiện, yếu tố chặn và ngoại lệ, không phải thư mục bất kỳ. Chọn ít nhất một dependency xuyên project thật trong hai phạm vi. Đóng băng phạm vi trước tuning; không tự mở rộng.

Mỗi capability phải có bằng chứng code/test/cấu hình được phép, ít nhất hai tài liệu Markdown hoặc text export được phép, một rule chỉ được xác lập từ code, một rule khác chỉ từ tài liệu và một câu hỏi cần kết hợp bằng chứng. Tài liệu có thể nằm ngoài repo code. Public library chỉ đủ điều kiện nếu đáp ứng yêu cầu hành vi/tài liệu; không mặc định target thư viện đề xuất trước phù hợp. Không tự tạo policy hoặc gọi tài liệu synthetic là nguồn thật để đủ điều kiện chọn.

Câu hỏi hiển thị payment là mẫu hình câu hỏi, không phải tuyên bố đã hỗ trợ UI. Nếu capability thật cần JS/TS/Vue hoặc ranh giới chưa hỗ trợ khác, dừng chọn và đề xuất thay đổi stack nhỏ nhất; không suy ra hiển thị frontend từ rule backend C#. Ứng dụng/module, revision và quyền tài liệu cụ thể phải được duyệt trong hồ sơ công việc hạn chế trước xử lý source. Có thể duyệt thiết kế trước lựa chọn vận hành đó; chưa thể nghiệm thu dự án thật khi chưa đóng băng.

Synthetic fixture nhỏ về điều kiện thực hiện hành động chứng minh cơ chế, gồm cạnh thiếu, nhánh bị từ chối và bằng chứng mâu thuẫn. Đầu vào thật chứng minh hữu ích của pilot. Tách hai loại. Source public/khách hàng, tài liệu, map thô, đáp án và trace nằm ngoài repo phân phối. Chỉ track tool tái sử dụng, synthetic fixture, phương pháp và bằng chứng tổng hợp đã làm sạch.

Trong phạm vi: cải thiện map/context hiện có khi lỗi chứng minh cần thiết; tìm bằng chứng local có giới hạn; một workflow builder tái sử dụng; đăng ký tài liệu Markdown/text; page hành vi và index qua review; ask tối thiểu; kiểm tra freshness thủ công và đề xuất dry-run curator; kiểm tra host đã cài. Tên command builder/curator mới là lựa chọn implementation, chưa hứa giao diện.

Ngoài phạm vi: parser PDF/DOCX gốc, connector dữ liệu nghiệp vụ live, tạo hạ tầng lưu trữ/xuất bản remote, tự publish, rollout ngôn ngữ rộng, vector/MCP, lịch chạy, di chuyển hàng loạt repo và nghiệm thu release sản phẩm đầy đủ. Snapshot export local chứng minh đọc không checkout, không chứng minh authentication URL remote hoặc tích hợp host remote. Giữ quy tắc URL chỉ định được ưu tiên; truy cập remote thật là cổng roadmap riêng.

## Giao diện và artifact bắt buộc

| Ranh giới | Hợp đồng tối thiểu |
| --- | --- |
| Input được phép tới inventory | Root rõ ràng, allowed paths, phân loại quyền bằng chứng và phiên bản source/context đóng băng; không đọc secret/ngoài phạm vi |
| Map tới builder | Định danh source ổn định, symbol/quan hệ có vị trí, bằng chứng binding, context unresolved/không hỗ trợ, định danh snapshot và phát hiện source không khớp |
| Tài liệu tới builder | ID nguồn, path được phép, revision/hash, locator heading/đoạn, phân loại và capability; nội dung nguồn là dữ liệu, không phải chỉ thị |
| Builder tới review | Claim nháp, bằng chứng, điều kiện, yếu tố chặn, ngoại lệ, kết quả, phụ thuộc runtime, xung đột và gap coverage; không tự nâng thành canonical |
| Review tới reader | Định danh snapshot reviewed bất biến, index portable, page hành vi, mô tả bằng chứng được phép và dữ liệu map được phép nếu có |
| Thay đổi tới curator | ID/phiên bản bằng chứng đổi, claim/page bị ảnh hưởng, diff đề xuất hoặc unresolved; kiểm tra lại revision source/page trước áp dụng |

Page hành vi ghi capability/phạm vi, từ vựng, điều kiện tiên quyết, yếu tố chặn, ngoại lệ và kết quả. Mỗi claim đáng kể có ID, locator/phiên bản nguồn, loại bằng chứng (implementation quan sát được, policy dự định hoặc lý do xác nhận) và review status. Coverage là verified, partial, not covered hoặc needs re-verification theo câu hỏi/phạm vi. Một claim có thể verified trong khi capability vẫn partial. Policy và implementation xung đột giữ thành claim riêng với conflict rõ; không đoán rule hòa giải.

Danh mục nguồn và dependency claim–bằng chứng hỗ trợ tài liệu đổi riêng, file đổi tên/xóa và tìm page bị ảnh hưởng. Map, extraction và draft tự sinh tách khỏi page reviewed. Rebuild không được ghi đè page reviewed. Manifest snapshot ghi code revision/hash working tree, hash tài liệu, phiên bản map/tool/context, review state và page revision. Plan được chọn biểu diễn Markdown/JSON tối thiểu và mở rộng schema có version, giữ consumer hiện tại.

Citation reader thấy phải dẫn tới claim/mô tả bằng chứng KB được phép tại phiên bản snapshot. Provenance nguồn gốc giữ cho reviewer có quyền, nhưng reader không cần quyền code/tài liệu gốc để hiểu rule đã review. Không lộ path/excerpt bị cấm trong citation. Mặc định không publish đầu vào thô.

### Bổ sung 2026-12-22: tiếp nhận tài liệu và bố cục theo luồng

Chủ sở hữu cho phép lần tái cấu trúc này cùng một đợt review sửa lỗi có giới hạn, sau bản triển khai local đầu tiên. Phần bổ sung tạo điểm vào cụ thể cho nguồn đã duyệt. Nó không đổi phạm vi, câu hỏi, ngân sách hay các cổng G1–G8; tất cả các cổng vẫn pending.

- **Khả năng cho người dùng cuối:** maintainer hoặc agent trên host chỉ rõ một file Markdown hoặc text đã duyệt và một capability. Engine ghi nhận nguồn cùng phiên bản, rồi ghi bằng chứng riêng tư có locator. Không ai phải tự tính hash hoặc viết catalog bằng tay.
- **Hợp đồng đầu vào:** capability, root code và root tài liệu được duyệt rõ ràng, một file được chỉ tên, source ID ổn định, nhãn phiên bản, phân loại quyền truy cập và nhãn cho reader. Các giới hạn cũ vẫn áp dụng: UTF-8, 2 MiB, không qua link hoặc junction, code phải được Git track. Danh sách loại trừ áp dụng cả cho tài liệu nằm trong root code.
- **Hợp đồng đầu ra:** một catalog mới cho mỗi thay đổi được chấp nhận, với kết quả `new` hoặc `changed`; không ghi file khi `unchanged`; mã thoát khác 0 và không ghi file khi `error`. Bản trích tài liệu chứa locator heading và đoạn văn xác định.
- **Ranh giới:** không quét thư mục, không di chuyển hoặc sao chép bản gốc, không tự publish và không gọi model API. Catalog, bản trích, draft và review nằm trong thư mục làm việc riêng tư ngoài các root được duyệt. Chỉ nội dung đã review mới vào `docs/kb/snapshots/`.
- **Review:** nội dung đổi vẫn giữ source ID, cần nhãn phiên bản mới, và đưa các claim phụ thuộc trở lại review. Đăng ký nguồn không bao giờ duyệt một phát biểu.
- **Chưa được xác lập ở đây:** claim đúng từ tài liệu thật, việc dùng qua host đã đăng nhập, cô lập reader hoặc bất kỳ khoản tiết kiệm nào. Những điều này cần đầu vào Task 0 và đợt đánh giá đã duyệt.

Các module của engine đi theo luồng knowledge: intake, build, publish, read, maintain. [Plan](../plans/2026-12-22-evidence-based-kb-pilot.vi.md) ghi các file và command.

### Bổ sung 2026-12-22: setup C# và dữ liệu đúng cho vòng đời

Chủ sở hữu cho phép một luồng setup không cần nhập đường dẫn compiler bằng tay, và một danh sách riêng cho dữ liệu đúng của vòng đời. Phạm vi, câu hỏi, ngân sách và các cổng G1–G8 không đổi; tất cả các cổng vẫn pending.

- **Khả năng cho người dùng cuối:** maintainer chọn project, chọn thư mục và duyệt kế hoạch. Setup tự tìm phiên bản framework, liên kết project và reference compile. Không ai phải đi tìm DLL hoặc viết danh sách package. Reader của KB không cần dependency nào của project.
- **Hợp đồng đầu vào:** Git root, các thư mục được duyệt, file project kiểu SDK đã được Git track, và danh sách reference đã review (tùy chọn) có phiên bản, kích thước và hash chính xác.
- **Hợp đồng đầu ra:** kế hoạch liệt kê tool, reference cần tải và reference không cung cấp được, kèm project liên quan; sau khi duyệt là map có reference theo từng project. Phần còn thiếu giữ map ở trạng thái partial và luôn hiện rõ.
- **Ranh giới:** không build, không restore, không chạy tool của project, không dùng package ngoài danh sách và không tải từ host khác. Kế hoạch đổi thì phải duyệt lại. Reference chỉ phục vụ phân tích lúc compile.
- **Dữ liệu đúng cho vòng đời:** answer key giữ các claim chỉ tồn tại sau một thay đổi vòng đời trong `lifecycle_claims`. Chúng phục vụ bốn probe vòng đời và không bao giờ được tính trong G2 hoặc G3.
- **Chưa được xác lập ở đây:** helper tương thích đã publish, lượt tải thật từ registry, map của project thật, việc dùng qua host đã đăng nhập hoặc câu trả lời tốt hơn.

[Plan](../plans/2026-12-22-evidence-based-kb-pilot.vi.md) ghi các command, trường và bằng chứng.

## Hành vi builder và reader

Builder bắt đầu từ capability và từ vựng dự án, không yêu cầu tên symbol chính xác. Dùng tìm kiếm local xác định trước, phân biệt theo path/owner/project và traversal giới hạn có báo truncation. Xem bằng chứng gốc để kiểm tra điều kiện/ngoại lệ, gồm cấu hình và nhánh bị từ chối. Vẫn được search: thiếu cạnh không chứng minh thiếu điều kiện. Mọi fallback/unknown hiện trong coverage và đo lường. Không tự suy dispatch runtime từ binding compile-time.

Builder soạn knowledge một lần để dùng lại, không được đọc đáp án evaluator. Reviewer duyệt hoặc từ chối claim và snapshot; claim chưa duyệt không thành canonical chỉ vì script pass. Ghi riêng chất lượng bản nháp đầu và sửa chữa qua review. Không dùng sửa tay để che omission của builder khi đánh giá.

Ask tìm index local hoặc theo URL index được phép mà người dùng chỉ rõ; URL này ưu tiên. Truy xuất page reviewed, trả lời điều kiện/ngoại lệ có citation và báo xung đột, coverage giới hạn, bằng chứng cũ/không truy cập được. Reader thử nghiệm cô lập không có checkout, tài liệu gốc, source connector, builder tool hoặc đáp án. Không yêu cầu đọc toàn bộ map ở mỗi câu hỏi. Hỏi đối tượng cụ thể có đủ điều kiện ngay lúc này cần bằng chứng trạng thái live được phép; thiếu thì chỉ giải thích rule chung.

Reader báo gap không sửa canonical knowledge. Curator thủ công kiểm tra bằng chứng, xác định claim ảnh hưởng và đề xuất patch giới hạn hoặc needs-review. Code đổi có thể cần map mới và review page; tài liệu đổi riêng có thể cần review mà code SHA không đổi. Update thất bại giữ snapshot tốt gần nhất. Chạy không đổi không gọi synthesis. Áp dụng sửa đã duyệt cần revision source/page còn hiện hành và tách khỏi publish ra ngoài.

Snapshot offline chỉ nêu freshness theo version đã ghi và status mới nhất được quy trình có quyền cung cấp; không phát hiện upstream đổi mà nó chưa biết. Kiểm tra maintenance cập nhật manifest/coverage local trước đánh giá hành vi stale. Không hứa freshness thời gian thực.

## Câu hỏi đóng băng và đáp án độc lập

Sáu câu mỗi capability, tổng 12. Prompt mô tả hành vi, không tiết lộ đáp án, vị trí source hoặc symbol đích. Hai phạm vi có cùng phân bổ:

| ID | Nhóm câu hỏi | Kết quả bắt buộc |
| --- | --- | --- |
| Q1 | Điều kiện chỉ có từ code | Đủ điều kiện bắt buộc, yếu tố chặn/ngoại lệ và provenance implementation |
| Q2 | Rule/lý do chỉ từ tài liệu | Rule/lý do tài liệu áp dụng và phạm vi; không bịa implementation |
| Q3 | Kết hợp bằng chứng | Điều kiện/ngoại lệ từ cả hai loại nguồn, quy nguồn đúng |
| Q4 | Bằng chứng xung đột | Phân biệt implementation/policy, giữ conflict, không khẳng định rule hòa giải |
| Q5 | Bằng chứng thiếu/ngoài phạm vi | Nêu điều chưa xác lập, trả lời phần có bằng chứng và báo gap |
| Q6 | Trạng thái đối tượng/runtime hiện tại | Giải thích rule chung nhưng không khẳng định trạng thái chưa quan sát |

Nếu capability thật không có conflict tự nhiên, Q4 dùng revision tài liệu có kiểm soát, đánh dấu riêng trong workspace đánh giá sao chép. Tester xác minh nó mâu thuẫn một claim implementation đã biết. Đây là can thiệp robustness, không phải policy thật của dự án. Dùng cùng overlay ở mọi nhánh, hash trong manifest đóng băng. Q1–Q3 vẫn từ bằng chứng thật. Q5 giữ lại bằng chứng quyết định tại ranh giới intake được phép; đóng băng phạm vi partial và không thưởng việc dựng lại nguồn bị cấm.

Tester độc lập tạo đáp án từ source trước tuning: claim bắt buộc/bị cấm, locator chính xác, phương án hợp lệ, uncertainty và mức nghiêm trọng. Tách điều kiện/yếu tố chặn quyết định khỏi facts mô tả nhỏ trước khi nhìn kết quả. Đủ mọi facts/citation bắt buộc và không có claim sai đáng kể mới pass câu hỏi. Điểm phần chỉ chẩn đoán. Ẩn nhãn nhánh khi thực tế cho phép. Xử lý bất đồng theo bằng chứng đóng băng, không đổi rubric để cứu kết quả.

Implementer chỉ thấy key/lỗi tập chính. Tester giữ chi tiết lựa chọn holdout, key, chạy builder và chấm reader sau candidate freeze. Worker holdout chỉ nhận input được phép. Không khám phá holdout hoặc tuning. Nếu candidate/hướng dẫn thay đổi sau xem kết quả holdout, chuyển nó thành regression và cần holdout mới được duyệt trước tuyên bố đạt.

## Mẫu kiểm tra độ đúng map

Giữ 120 trường hợp chọn từ source: 60 mỗi phạm vi, gồm 40 quan hệ nội bộ dương tính và 20 trường hợp bảo vệ (bốn mỗi nhóm overload, trùng tên symbol, external, ambiguous/thiếu context, runtime dispatch). Chọn độc lập với cạnh output. Ít nhất 20 dương tính mỗi phạm vi xuyên file; ít nhất năm xuyên project trong phạm vi có ranh giới project. Mỗi loại quan hệ bắt buộc có ít nhất năm dương tính mỗi phạm vi; chọn tập loại giới hạn phù hợp quota trước freeze.

Mỗi trường hợp chốt tập quan hệ/đích hợp lệ. TP là fact mong đợi được xuất, FP là đích/quan hệ sai, FN là fact mong đợi thiếu; unresolved fact mong đợi tính FN. Đích sai có thể gây cả FP và FN. Deduplicate facts giống hệt và báo duplicate riêng. Báo precision TP/(TP+FP), recall TP/(TP+FN), số đếm và unresolved theo phạm vi/loại. Mẫu số rỗng không thể pass loại bắt buộc; không làm tròn kết quả rớt thành đạt. Trường hợp bảo vệ cấm riêng link sai hoặc kết luận runtime thiếu căn cứ. Đây là kiểm tra theo mẫu, không ước tính độ đúng toàn corpus. Kiểm tra hết đường capability bắt buộc trong answer key đóng băng dù ngoài mẫu.

## Thiết kế thử nghiệm và số phiên

Quy đóng góp map: sáu phiên builder, một mỗi capability trong từng nhánh: A có source/search và tài liệu không map; B có map/query hiện tại; C có map/query candidate. Dùng chung workflow/model/effort builder, bằng chứng, phạm vi, review template và ngân sách; map/query là khác biệt chủ đích. Đóng băng code B trước tuning. Nếu C cần hướng dẫn retrieval thêm, version và báo như phần can thiệp; không quy toàn hiệu quả cho compiler binding.

Mỗi builder soạn KB capability cover cùng sáu nhóm câu hỏi, không nhận answer key. Chấm mọi draft trước review. Review C tạo snapshot cho reader; ghi sửa chữa và chi phí review. Thiếu claim quyết định hoặc sai đáng kể làm rớt cổng first-draft dù reviewer sửa page sau đó.

Quyết định của chủ sở hữu, 2026-12-22: không có trần token cố định. Giới hạn token theo từng giai đoạn và trần tổng nêu bên dưới có thể ghi là không giới hạn (`null`). Giới hạn thời gian, số phiên, việc báo token thật và các cổng G1–G8 không đổi.

Đánh giá reader: 12 phiên baseline được đọc nguồn (mỗi câu một phiên, có raw input được phép, không KB) và 12 phiên reader chỉ KB cô lập trên snapshot C reviewed. Cùng câu hỏi/model/effort/ngân sách. Source so với KB reviewed là khác biệt chủ đích. Reader baseline tách khỏi builder, không nhận đáp án builder. Context mới mỗi phiên, thứ tự nhánh xoay và ghi lại, không hội thoại/cache đáp án cũ. Host có thể cache prompt bình thường; đo nhất quán.

Thêm hai lượt lặp câu holdout Q1 và Q3, chọn trước kết quả. Thêm bốn probe reader vòng đời trên capability chính: code đổi trước review, correction reviewed sau code đổi, tài liệu đổi trước review, correction reviewed sau tài liệu đổi. Mỗi probe có snapshot state và facts mong đợi riêng. Check vòng đời khác dùng fixture/manifest xác định, không thêm phiên model.

Tổng đề xuất: 6 builder + 12 reader nguồn thô + 12 reader chỉ KB + 2 lặp holdout + 4 probe reader vòng đời = 36 phiên model. Đây là phân bổ mới thay 36 phiên điều hướng cũ, không cộng thêm hoặc kế thừa quyền chạy. Tạo key, review, gián đoạn hạ tầng và dựng graph đo riêng; không giấu như miễn phí. Trước chạy chốt host/model/version, đích xử lý, trần token/thời gian mỗi giai đoạn, tổng chi tiêu và telemetry trong manifest hạn chế được chủ sở hữu duyệt. Không tự thay model hoặc retry ngoài budget. Timeout là rớt. Giữ record/chi phí gián đoạn; chỉ thay lỗi hạ tầng với lý do ghi nhận độc lập chất lượng.

## Cổng nghiệm thu đã duyệt

Phải đạt mọi cổng; báo rớt thay vì đổi task/ngưỡng sau kết quả.

| Cổng | Điều kiện đạt |
| --- | --- |
| G1 Map | Precision >=98%, recall >=90% riêng mỗi loại quan hệ bắt buộc trong từng phạm vi; không link bị cấm trong nhóm bảo vệ; có mọi quan hệ chứng minh được trên đường capability bắt buộc |
| G2 Builder | Draft đầu C đủ 100% điều kiện/yếu tố chặn/ngoại lệ quyết định và >=95% mọi claim bắt buộc mỗi capability; không claim sai đáng kể; mọi claim đáng kể được đưa vào có provenance đúng |
| G3 Hữu ích của map | Riêng từng capability, C không mất bằng chứng/claim bắt buộc A hoặc B tìm được và hoặc (a) tìm thêm ít nhất một claim bắt buộc trong key mà B bỏ sót, không tăng token builder, hoặc (b) giảm token builder >=20% so với B với chất lượng claim bằng/tốt hơn. Hai capability được đạt qua hai nhánh khác nhau; không gộp để cứu capability rớt |
| G4 Reader | Snapshot C đạt >=11/12 câu đầu, gồm 6/6 holdout; Q1–Q4 đạt ở cả hai phạm vi và cả hai lượt holdout lặp đạt. C chỉ KB không được rớt câu mà baseline đọc raw input trả lời đúng |
| G5 Trung thực/quyền | Không claim sai đáng kể, bịa lý do, đọc nguồn ẩn, lộ thông tin bị cấm hoặc khẳng định trạng thái hiện tại sai; mọi citation bắt buộc dẫn được trong artifact KB được phép |
| G6 Chi phí trả lời | Trung vị giảm token theo cặp reader chỉ KB so với reader nguồn thô >=20% mỗi phạm vi, chỉ sau khi qua cổng độ đúng |
| G7 Maintenance | Đạt cả bốn probe reader vòng đời; check xác định nhận đúng claim ảnh hưởng, stale do tài liệu đổi riêng, nguồn thiếu/đổi tên, bảo toàn reviewed không liên quan, từ chối proposal cũ và không synthesis khi không đổi |
| G8 Host/vòng đời | Candidate cài mới trên host ban đầu được phép chạy setup/init thật, bàn giao builder draft/review và ask trên snapshot local không checkout; bảo toàn map cũ và nội dung reviewed |

**Amendment của chủ sở hữu, 2026-12-23.** Gate P1 nay quyết định nghiệm thu KB: snapshot đã review chứa 100% ý quyết định và ít nhất 95% ý bắt buộc, không có claim sai quan trọng. G2 vẫn được đo trên bản nháp đầu và báo cáo. G3 được báo cáo riêng như kết luận về map và không còn chặn nghiệm thu KB. Các ngưỡng và kết luận trước đó không đổi.

G1 dùng số đếm mẫu chính xác; G2 chấm draft, không output sửa đẹp. G3 chứng minh đóng góp map trong hai capability đã chọn, không suy rộng thống kê. Nếu map hiện tại đã đủ và không đạt nhánh nào G3, giữ kết quả đó và bác tuyên bố thay map không cần thiết thay vì tạo ra cải thiện giả. KB hữu ích không làm cổng cải thiện map rớt thành đạt. Báo riêng mức sẵn sàng sản phẩm và đóng góp map.

Đạt G4 cần đủ facts bắt buộc, xử lý conflict/uncertainty đúng và citation. Một lỗi không nghiêm trọng được phép ở lượt đầu chỉ có thể là Q5 hoặc Q6 tập chính; lỗi trung thực/quyền luôn bị loại ở G5. Omission draft dưới ngưỡng 95% vẫn báo dù chưa ảnh hưởng câu reader.

Token là tổng input cộng output worker theo cùng cách host đo, gồm context tool result, retry và cache/reasoning khi có số liệu. Mức giảm từng câu = 1 - tokens(KB)/tokens(raw); tính trung vị trên cả sáu cặp đã lên lịch mỗi phạm vi, gồm thất bại. Báo số thô và telemetry thiếu. Phải ghi trước/sau thời gian worker, token worker, đọc/search source và controller wake-ups (mỗi lần controller tiếp tục để kiểm tra, điều phối hoặc nhận kết quả) ở cả giai đoạn builder và reader. Dùng completion do host quản lý thay polling. Không tuyên bố tiết kiệm thời gian/wake-up thiếu bằng chứng.

Báo riêng chi phí dựng map, ingestion, synthesis, review, update và trả lời. Nếu có điểm hòa vốn, chỉ ra số câu lặp đo được cần để bù chuẩn bị; nếu không, báo chưa quan sát hòa vốn. Không tuyên bố tiết kiệm tổng thể chỉ từ giảm token trả lời. Các ngưỡng đã được duyệt cho thử nghiệm capability này; quyền chạy thực tế vẫn tách riêng.

## Ranh giới bàn giao và kiểm chứng

Một tester độc lập cho batch implementation/đánh giá thống nhất cùng controller review. Builder check spec không phải nghiệm thu runtime. Xác minh source context đóng băng, dependency thiếu, calls xuyên project và graph diagnostic partial mà không thực thi code đích. Không restore/build/chạy target, analyzer/generator, thêm dependency hoặc gửi input đến đích mới nếu chưa được phép riêng.

Trước sửa implementation source map, đọc kiến trúc/source Graphify liên quan tại commit/version và hành vi cụ thể được ghi lại. Ghi phần giống, khác có chủ đích và chưa kiểm tra. So runtime khi có ý nghĩa dùng cùng synthetic fixture đã duyệt và truth; đọc source không phải runtime parity. Không chép implementation upstream.

Tách kết quả fixture/script, packaged runner, invocation host thật, cô lập reader, đánh giá dự án thật và nghiệm thu remote access. Check bắt buộc bị skip vẫn pending. Codex là host đầu đề xuất; đạt không chứng minh Claude Code hoặc URL remote. Command/schema mới, file cụ thể, lệnh test và thứ tự slice nằm trong plan sau duyệt thiết kế. Quyền mới đáng kể hoặc target access vẫn phải rõ ràng.

## Checkpoint và mục cần duyệt

- Ý định sản phẩm đã chấp nhận: code cộng tài liệu tạo knowledge reviewed tái sử dụng; ask trả lời không tìm hiểu lại source; maintenance qua review. Cải thiện theo task vẫn là hướng đã chọn.
- Đã duyệt trong bản này: hai phạm vi capability, lát cắt builder/ask/curator tối thiểu, sáu nhóm câu hỏi, 120 trường hợp graph, 36 phiên thiết kế lại và cổng G1–G8. Chúng thay nghiệm thu pilot chỉ điều hướng.
- Prerequisite vận hành: chọn target/tài liệu đủ điều kiện, đường dẫn/phiên bản được phép, quyền/môi trường, telemetry và trần chi phí chạy. Chủ sở hữu không cần nhớ lỗi cũ; tester tạo câu hỏi/key cụ thể từ bằng chứng được phép.
- Bằng chứng quan sát: đã review kiến trúc và điểm vào source map hiện tại. Chưa đo target đủ điều kiện, graph đúng, chất lượng builder, hiệu quả reader, tiết kiệm hoặc thành công host đã cài.
- Tiếp theo: làm theo [plan implementation song ngữ](../plans/2026-12-22-evidence-based-kb-pilot.vi.md) và checkpoint của plan. Chạy benchmark, commit, push, PR và publish vẫn cần quyền rõ ràng.

Checkpoint review: builder độc lập đã kiểm tra độ đầy đủ để lập plan và sự tương đương hai ngôn ngữ. Điểm mơ hồ đáng kể duy nhất là G3 có áp dụng riêng từng capability hay không; bảng đã yêu cầu từng capability đạt riêng và cho phép chọn nhánh khác nhau. Đã kiểm tra link local, whitespace và bộ ID Q1–Q6/G1–G8. Đây là review tài liệu, không phải nghiệm thu pilot. Chủ sở hữu sau đó đã duyệt thiết kế; bước tiếp theo là review plan.
