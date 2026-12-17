# Báo cáo hoàn tất: Source Map TypeScript v1

**Kết luận: Đạt gate điều hướng TypeScript v1 bằng CLI local.** Có thể chuyển sang bước tiếp theo trong phạm vi đã kiểm chứng. Đây không phải compiler TypeScript hay call graph lúc chạy. Chưa quét project thật của khách hàng, chưa chạy qua plugin host, không cài thêm dependency, không commit hay push.

## Đã làm

- Dùng Tree-sitter hiện có để quét `.ts`, `.tsx`, `.mts` và `.cts`. Giữ vị trí nguồn, khai báo chứa lời gọi, lời gọi top-level và chẩn đoán cú pháp. Lỗi có thể phục hồi không làm chết lượt quét.
- Trích kiểu khai báo thông dụng: class và thành viên, hàm và closure, interface, type alias, enum, namespace, quan hệ kế thừa được hỗ trợ, import và re-export tương đối.
- Nối lời gọi có dữ kiện rõ từ scope, import hay receiver được hỗ trợ. Giữ lý do `unresolved` khi mơ hồ, chỉ dùng kiểu, truy cập động hoặc phát hiện gán lại. Cạnh `INFERRED` chỉ là suy luận từ mã nguồn.

## Kết quả đo cuối

| Gate | Kết quả |
| --- | --- |
| Regression đầy đủ | **94/94** pass sau cleanup (48,741 giây ở lần chạy cuối); baseline trước thay đổi **70/70** pass. |
| Acceptance TypeScript | **14/14** pass. Fixture chính khớp **17/17** khai báo, **7/7** liên kết module và **9/9** lời gọi theo đúng file, dòng, caller, đích. Có ca âm shadowing, type-only, barrel xung đột, computed call, TSX, lỗi cú pháp, top-level, query và JSON lặp lại. |
| Review độc lập | **9/9** lời gọi có đích chính xác và **8/8** ca âm có lý do unresolved, không sinh cạnh sai. Đã kiểm lại static block, class expression, object method, abstract signature, gán member qua namespace/prototype và import chứa escape. |
| CLI trên repo giả lập | **80/80** file, đúng **60/60** cạnh; **800/800** file, đúng **600/600** cạnh. Cả hai không có cạnh sai, thiếu hoặc trùng; 0 file bị bỏ qua, 0 diagnostic, hai lần chạy cho JSON giống hệt. Lần chạy 800 file mất **10,336 giây** và **2,002 giây** trên máy test, không phải cam kết tốc độ. |
| Độ sâu và vòng lặp | Một chuỗi **1.200 file re-export** vẫn tìm đúng đích, không lỗi hay bỏ file. Fixture **1.300 khối lồng nhau** chạy được và nối đúng lời gọi. Có test barrel bị vòng. |
| C# và refactor | So JSON 4 file C# với HEAD và 6 fixture C# qua reviewer độc lập: cả hai phép so đều giống từng byte. Hai graph TypeScript chính và đối kháng cũng giống từng byte trước/sau cleanup. `git diff --check` không báo lỗi khoảng trắng. |

## Đối chiếu Graphify 0.9.130

Chạy Graphify local ở chế độ code-only trên cùng fixture. Đã đọc [dispatch](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extract.py) và [resolver](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extractors/resolution.py) của Graphify. Cùng dùng Tree-sitter và tách lượt trích xuất khỏi lượt nối quan hệ. Tool của mình cố ý giới hạn lookup vào các file được phép và ghi rõ tình trạng không chắc.

| Fixture | Tool của mình | Graphify |
| --- | --- | --- |
| Fixture chính | **9/9** đích đúng và không có đích thừa tại các ca dương | **9/9** ở các ca dương, nhưng nối sai một lời gọi có tên bị tham số che khuất. Có một cạnh tới khai báo interface không tính là sai, vì đó là khác biệt chính sách so với phạm vi v1 của mình. |
| Fixture đối kháng độc lập | **9/9** ca dương chính xác; **8/8** ca âm unresolved | Có đích đúng tại **6/9** ca dương; chỉ **5/9** hoàn toàn chính xác vì một ca còn có cạnh thừa sai. **9 cạnh sai đích** trên toàn bộ vị trí đo. |

Đây là số đo trên fixture, không phải tỷ lệ chính xác cho mọi repo hay tuyên bố vượt Graphify nói chung. Graphify còn nối trực tiếp một số JSX component tag; v1 của mình chưa làm. Không có `tsc` để đối chiếu compiler trong môi trường test; đích kỳ vọng được kiểm từ source và review độc lập.

## Giới hạn và bước kế tiếp

Chưa mô hình hóa alias trong `tsconfig`, package exports, inference global/ambient liên file, JSX component tag, dispatch runtime, hoặc nhiều trường hợp member qua kiểu cấu trúc và kế thừa. Với mutation gián tiếp, chẳng hạn ghi đè method qua một alias của receiver, graph vẫn có thể chỉ đến khai báo gốc, nên không dùng graph làm bằng chứng duy nhất khi phân tích tác động.

Lệnh để tái chạy khi cần, không phải thao tác bắt buộc cho người dùng:

```text
python -B -m unittest discover -s tests
python -B tests/measure_typescript_source_map.py --files 80 800
git diff --check
```

Xem [đặc tả v1](../specs/2026-12-17-typescript-navigation-v1.vi.md) và [tài liệu CLI](../SOURCE_MAP_CLI.md). Gate tích hợp tiếp theo: chọn một repo TypeScript thật được duyệt để quét local, rồi kiểm chứng plugin host gọi adapter từ đầu đến cuối.
