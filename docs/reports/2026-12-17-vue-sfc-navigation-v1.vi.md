# Kết quả kiểm định điều hướng Vue single-file component v1

[Bản tiếng Anh](2026-12-17-vue-sfc-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-vue-sfc-navigation-v1.vi.md) · [Kế hoạch](../plans/2026-12-17-vue-sfc-navigation-v1.vi.md)

## Fixture CLI và tương thích

Đạt 2/2 test tập trung. [Fixture Vue bảy file](../../tests/test_vue_navigation.py) nối đúng cả sáu vị trí import script và năm vị trí component trong template, không có cạnh thừa. Ba import và mười quan sát tag giữ trạng thái chưa phân giải. Hai lần build cho output giống từng byte. Ca riêng kiểm vùng không biên dịch/raw/dynamic, slot, script typed/trùng, tên native, cách khớp chữ hoa thường theo chiều, key escape/prototype, đường dẫn literal và cách phát hiện binding bị gán lại hoặc trùng. Block Pug ngoài hỗ trợ không làm mất import script đã xác minh riêng.

Output hỗn hợp C#/TS/JS/Web Forms/Razor/Blazor giống từng byte so với `18bdd2e` (SHA-256 `db525dd52fe20df595d0d755584b2bc72ed0b6c6886ca9b641fca6c68fd69182`). Graph Vue trên cùng fixture đối chiếu cũng giữ nguyên sau hardening (`cf75a4e2e7a7a6599c0cc57050cdb0498b23e50cdebb147bb4f5c042fe50577a`).

## Đối chiếu Graphify

Tham khảo [cách đăng ký component Vue 2](https://v2.vuejs.org/v2/guide/components-registration.html) và [mã `resolveAsset`](https://github.com/vuejs/vue/blob/v2.7.16/src/core/util/options.ts#L442-L465) đã chốt phiên bản. Chỉ triển khai ứng viên local exact/camel/Pascal và chủ động không nối khi có nhiều khóa đích cạnh tranh.

Graphify **0.9.130** chạy local bằng `extract --code-only --no-cluster` trên cùng fixture. Graphify tạo chín cạnh `imports_from`, một `imports` vào symbol JavaScript, một `dynamic_import` và không có cạnh component template trên fixture này. Graphify cũng ghi nhận import trong script setup/trùng và ký hiệu đại diện cho một số alias/query không phân giải. Gate của mình tách import từ script thường đã kiểm khỏi liên kết component đăng ký local tường minh. Đây là kết quả trên fixture, không phải xếp hạng chung.

## Kiểm chứng mã thật công khai

Trên tám file Vue được phép từ [Vue HackerNews 2.0](https://github.com/vuejs/vue-hackernews-2.0/tree/98399b55c6f1da4197840ba76189795b3e95be0f/src), cả **6/6** vị trí import và tag đều khớp source:

| SFC | Dòng tag | Dòng import | Đích |
| --- | --- | --- | --- |
| `views/ItemView.vue` | 20 | 31 | `components/Spinner.vue` |
| `views/ItemView.vue` | 23 | 32 | `components/Comment.vue` |
| `views/ItemList.vue` | 13 | 23 | `components/Item.vue` |

Không có file bị bỏ qua hay chẩn đoán. Build lặp lại cho output giống từng byte. Chỉ quét tĩnh bằng CLI, không chạy script, webpack, dependency hay runtime framework.

## Review độc lập và regression

Regression cuối đạt **106/106** test trong 27,866 giây. Review độc lập kết luận đạt: năm cạnh chính xác trên bộ held-out có 15 file Git theo dõi và 14 file được phép, cộng 14 probe âm. Các lần chạy trên tám file mã thật đều khớp 6/6, không có chẩn đoán và output lặp lại giống từng byte.

## Giới hạn

Chưa xử lý binding Vue 3 setup/macro, alias hoặc đường dẫn không đuôi, đăng ký global/động, slot hay interpolation thô, điều kiện runtime, bundler hay host plugin.
