# Kế hoạch triển khai điều hướng TypeScript v1

[Bản tiếng Anh](2026-12-17-typescript-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-typescript-navigation-v1.vi.md). Đối chiếu Graphify commit `27692ddcecec0e183315329e8f418a7c1ff62244`, `graphify/extract.py`, `graphify/extractors/resolution.py`. Chỉ chạy Graphify trên fixture giả lập.

1. Baseline. Ghi regression hiện tại và phiên bản Graphify; reviewer độc lập kiểm tra quyết định ưu tiên độ đúng và gate.
2. Trích xuất. Viết test fail trước cho từng đuôi file, khai báo, quan hệ chứa và cú pháp phục hồi được. Thêm dispatch và extractor TypeScript; ghi vị trí và giới hạn phạm vi. Chạy test trọng tâm và regression.
3. Quan hệ. Viết test fail trước cho module tương đối, alias, re-export và lời gọi dương/âm. Thêm resolver riêng dựa trên dữ kiện trong inventory. Chạy regression sau mỗi phần.
4. Đo lường. Chạy build/query trên fixture đã lưu; đếm theo nhóm, dùng compiler làm chuẩn nếu đã được phép và có sẵn, chạy Graphify trên cùng nguồn. Kiểm tra tính lặp lại và repo giả lập lớn. Ghi mẫu số, cạnh sai, ca cố ý unresolved và giới hạn.
5. Review độc lập và làm sạch. Reviewer kiểm tra thiết kế, code và test rồi chạy lại kết quả. Sửa lỗi thực sự bằng test regression trước. So sánh đầu ra graph trước/sau khi refactor không đổi hành vi. Cập nhật CLI reference và ghi kết quả. Không commit hay xuất bản trong bước triển khai.
