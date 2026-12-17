# Báo cáo kiểm chứng điều hướng shell tĩnh

Đọc .sh và .bash UTF-8 có giới hạn. Chỉ ghi khai báo hàm đơn giản hoàn chỉnh và lệnh dot/source đầu file có mốc đường dẫn script. Mốc entry-script giả định chạy qua đường dẫn có dấu gạch chéo, thư mục ổn định và tên đường dẫn không bị tách từ hoặc glob ngoài dự kiến. Mốc Bash source-file được ghi riêng. Đây là dữ kiện viết trong file, không phải phân giải khi chạy.

## Bằng chứng

- Năm file fixture được phép cho năm khai báo hàm đúng (có cả hàm có điều kiện) và ba cạnh source đúng đích. File ngoài phạm vi và file Git không theo dõi không lọt vào graph. Fixture kiểm tra chuỗi/comment, here-string, nhiều here-doc/bỏ tab, nối hàng logic, substitution, cấu trúc hỏng/chưa đóng và vị trí byte gốc.
- Graphify 0.9.130 chạy code-only cùng năm file cho 15 nút và 12 cạnh (năm contains, năm defines, hai imports_from). Hai bên nhận ra cùng năm khai báo hàm. KB sinh 10 nút/tám cạnh (năm contains, ba cạnh shell source chính xác). Cách biểu diễn khác nhau, không khẳng định tương đương trên mọi shell.
- [Script CI của git/git v2.49.0](https://github.com/git/git/tree/683c54c999c301c2cd6f715c411407c413b1d84e/ci): ba liên kết source tại 6:11 từ install-dependencies.sh, run-build-and-tests.sh và run-static-analysis.sh tới ci/lib.sh. Hàm skip_branch_tip_with_tag ở 69:1, is_usable_git_repository ở 91:1, begin_group ở 5:2 và có điều kiện. Bốn file ghi 15 khai báo hàm (14 trong thư viện) và ba chẩn đoán case. Sau ranh giới khó xác nhận, tool dừng thay vì đoán. Không chạy script.
- Link Github workflow 335/336/442 cột byte 12 vẫn cùng ID và ý nghĩa. Graph trước đó giữ nguyên sau khi tách riêng khác biệt phân loại Bash, khai báo, chẩn đoán và cạnh source (SHA-256 6ebbcb56fd70eff71fa2001d3ff73ed2038a470dc273b42dc72426eb0bcb6b61).

Graphify và KB cùng nối start.sh:3 tới env.sh. Graphify nối ./cwd.sh tại start.sh:5 khi chưa có mốc thư mục; KB chủ động không suy đoán. KB còn nối mốc entry-script rõ ràng tại start.sh:4 và mốc file Bash đang đọc tại bash.bash:2.

Regression cuối: 124/124 trong 53,137 giây, gồm năm test shell tập trung. Review độc lập xác nhận ba link shell, ba link CI, các khai báo thư viện và ranh giới case, cùng các chốt cấu trúc hỏng, tiền tố và here-doc. Hai lượt quét thật giống từng byte, không bỏ file và chỉ có ba chẩn đoán case có chủ đích.
