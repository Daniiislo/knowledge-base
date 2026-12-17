# Báo cáo kiểm chứng điều hướng CI YAML

## Phạm vi và giới hạn

Bộ đọc chuẩn Python có giới hạn chỉ lập bản đồ workflow GitHub Actions trực tiếp và manifest GitLab ở gốc. Nó ghi vị trí job, needs nội bộ và đường dẫn script GitHub đơn giản. Công cụ không chạy CI, không diễn giải biểu thức, không đọc nguồn include và không xuất lệnh, bí mật hay giá trị biến môi trường. Cấu trúc YAML mơ hồ được chẩn đoán hoặc bỏ qua, không đoán quan hệ. Cả hai profile được kiểm tra bằng fixture và workflow thật trong repo Git công khai đã cố định phiên bản.

## Bằng chứng tái lập

- Fixture 10 đường dẫn có bốn khai báo job, hai quan hệ needs nội bộ và một quan hệ script, đều kiểm tra tọa độ. Ba cấu trúc cố tình không được hỗ trợ tạo chẩn đoán; năm đường dẫn bị bỏ qua theo profile hoặc do chưa đọc nội dung script. Các ca bổ sung kiểm tra ranh giới flow/chuỗi nhiều dòng, block scalar, BOM/CRLF, khóa có escape/trùng, phân biệt hoa thường, shell, checkout, thư mục làm việc và needs GitLab trỏ ra ngoài hoặc có matrix.
- Graphify 0.9.130 ở chế độ code-only trên cùng 10 đường dẫn cho 33 nút, 27 cạnh contains, không có quan hệ CI needs hoặc script. Graphify ghi nhận nguồn alias không thể hoàn tất. Tool này bổ sung các liên kết hẹp có bằng chứng thay vì duyệt mọi trường YAML.
- [Workflow công khai git/git v2.49.0](https://github.com/git/git/blob/683c54c999c301c2cd6f715c411407c413b1d84e/.github/workflows/main.yml): needs tại 108:12 và 133:13/24, đường dẫn script tại 335:12, 336:12 và 442:12 đều đúng. [Manifest GitLab cùng phiên bản](https://github.com/git/git/blob/683c54c999c301c2cd6f715c411407c413b1d84e/.gitlab-ci.yml) nối đúng test:mingw64 với build:mingw64 tại 135:13 và test:msvc-meson với build:msvc-meson tại 179:13. Chỉ quét đường dẫn được phép, không chạy workflow.
- Kết quả graph C#, Razor, Blazor và project chọn lọc trong eShop giữ nguyên từng byte so với c355bfe (SHA-256: 2727669eab1114b06abb5a9211f474956864d6e00dbe40b7ff9a4f5118b20a83).

- Regression cuối: 115/115 trong 52,989 giây, gồm năm test YAML tập trung. Review độc lập xác nhận 11 cạnh trên 13 đầu vào riêng, đạt 17/17 ca kiểm tra biên. Hai lượt quét công khai cho kết quả giống từng byte, không chẩn đoán: GitHub 13 job/23 cạnh CI với sáu điểm nguồn chính xác, GitLab 11 job/hai cạnh needs với hai điểm nguồn chính xác.
