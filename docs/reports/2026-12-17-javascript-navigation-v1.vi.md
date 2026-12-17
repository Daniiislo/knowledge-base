# Kết quả kiểm định điều hướng JavaScript v1

[Bản tiếng Anh](2026-12-17-javascript-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-javascript-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-javascript-navigation-v1.vi.md)

## Kiểm thử tổng thể và review

Lượt regression cuối (`python -B -m unittest discover -s tests`) đạt 95/95 test trong 45,226 giây. Review độc lập kiểm tiếp bảy ca phải tránh nối nhầm, bảy ca dương trên mã công khai và ba ca âm; tất cả đều đạt. Kết luận đạt trong phạm vi CLI nêu dưới đây.

## Kiểm định CLI với fixture

[Fixture nghiệm thu](../../tests/fixtures/javascript_navigation/src/) quét 25 file, không bỏ qua file nào; có 62 node, 7 cạnh import và 28 vị trí gọi ghi nhận được. Cả 15 cạnh mong đợi đều đúng file, dòng, cột byte và đích; 13 lời gọi còn lại giữ trạng thái chưa xác định. Hai lần build có output giống từng byte. 10 chẩn đoán trong 8 file đến từ các ca cố tình đưa vào: cú pháp lỗi, mơ hồ hoặc ngoài phạm vi. Fixture bao phủ script trình duyệt và IIFE, call qua alias/default/namespace/re-export ESM, call cục bộ trong CommonJS, phân giải JS/TS chung dự án, class/constructor, optional call và biểu thức JSX. Ca âm kiểm tra ranh giới thư mục, đuôi file trùng ứng viên, tài nguyên bị nhận nhầm, shadowing theo scope, giả định loader và grammar TSX dễ nhầm.

## Đối chiếu Graphify trên cùng fixture

Hai công cụ quét cùng mã giả lập. Đã tham chiếu [dispatcher](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extract.py) và [resolver](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extractors/resolution.py); chạy Graphify **0.9.130** local với `extract --code-only --no-cluster`. Graphify dùng grammar riêng cho JavaScript; bản này dùng TSX đã duyệt và không tạo cạnh khi cú pháp mơ hồ hoặc nằm ngoài hỗ trợ.

Graphify tạo 18 cạnh `calls`; 10/15 đích mong đợi trùng theo file gọi, dòng gọi và đích sau khi chuẩn hóa nhãn method. Trên fixture này, các cạnh thiếu là một alias, một re-export, lời gọi constructor và hai optional instance call. Có cạnh đúng đích nhưng quy về owner rộng hơn trong IIFE hoặc callback JSX. Các cạnh thêm có ca biến import bị tham số che, chọn một trong hai đuôi file, import trong JS trỏ sang TypeScript, và đích trong ca `eval`/`with`. Graphify cũng nối đúng lời gọi vào hàm được export trong file có biểu thức so sánh; bản mình chủ động không nối do TSX đọc thân hàm mơ hồ. Đây là đối chiếu trên fixture, không phải xếp hạng tổng quát.

## Kiểm tra mẫu mã thật công khai

Chỉ chạy CLI phân tích tĩnh. Không thực thi package script, JavaScript hoặc công cụ build; không đọc mã khách hàng.

| Bộ mã | File JS quét | Ngoài phạm vi | Cạnh import | Cạnh call | Chẩn đoán |
|---|---:|---|---:|---:|---:|
| [Axios](https://github.com/axios/axios/tree/b2cb45d5a533a5465c99559b16987e4d5fc08cbc/lib) `lib/` | 61 | 4 Markdown | 141 | 192 | 0 |
| [jQuery](https://github.com/jquery/jquery/tree/f79d5f1a337528940ab7029d4f8bbba72326f269/src) `src/` | 115 | 1 JSON | 0 (AMD làm sau) | 176 | 0 |

Mỗi bộ cho output lặp lại giống từng byte. Tám vị trí và đích kiểm tra theo source đều đúng: bốn call xuyên file của Axios (hai từ `buildFullPath`, một từ `Axios`, và `createInstance → bind`), bốn call trong `src/ajax.js` của jQuery (hai call đến `inspectPrefiltersOrTransports`, rồi `ajaxHandleResponses` và `ajaxConvert`). Không dùng tổng số cạnh để khẳng định các đích chưa được kiểm đều đúng.

## Giới hạn

Chưa nối CommonJS/AMD xuyên file, JSX tag, package, biến toàn cục trình duyệt, URL tới backend, template Vue, hoặc kiểm tra đầy đủ ECMAScript. Không cố nối khi gặp cú pháp TSX không hỗ trợ, import attribute, ESM trong `.cjs` hoặc phạm vi động do `eval`/`with`. Đây là kiểm chứng CLI source map, chưa kiểm chứng trên host plugin.
