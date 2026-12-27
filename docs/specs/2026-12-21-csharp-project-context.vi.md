# Ngữ cảnh C# theo project

Xem [bản tiếng Anh](2026-12-21-csharp-project-context.md). Manifest local đã duyệt gán file được phép quét cho từng project. Mỗi project có một compilation; compiler chỉ thấy các project được tham chiếu. File dùng chung qua Compile Include có thể tham gia nhiều compilation nhưng graph chỉ xuất một vị trí nguồn. Dùng metadata local tin cậy, global usings và defines; không build, restore hay chạy analyzer/generator. Từ chối phạm vi không khớp, chu trình và đường dẫn không an toàn. Không truyền manifest thì giữ chế độ hiện tại. Khi đo phải báo số cạnh đúng, sai, bỏ sót và giữ nguyên map cũ.

## Thiếu framework và SDK khác (2026-12-27)

Trước đây setup dừng cho cả repository khi một project dùng phiên bản .NET không có tham chiếu trên máy, dùng SDK khác như `MSTest.Sdk`, hoặc chỉ có target mobile. Giờ setup chạy tiếp và ghi từng trường hợp vào plan để người dùng duyệt:

- **Không có tham chiếu cho phiên bản đó:** setup đề xuất phiên bản gần nhất đã cài, ưu tiên bản mới hơn. Điều kiện và define của compiler vẫn theo phiên bản mà project khai báo. API khác nhau giữa hai bản sẽ không được nối.
- **SDK khác:** project được đọc như project .NET thường. Không biết được package và using mà SDK đó tự thêm.
- **Chỉ có target theo nền tảng, như Android:** project được đọc mà không có tham chiếu của nền tảng.
- Điều kiện `IsOSPlatform` được tính cho Windows, hệ điều hành duy nhất mà setup hỗ trợ.

Setup vẫn từ chối project không khai báo SDK, project không có target .NET hiện đại, và máy không có tham chiếu nào dùng được.

**So với Graphify:** phần so sánh trong [spec compilation support](2026-12-23-csharp-compilation-support.vi.md) (v0.9.130) vẫn đúng. Graphify đọc C# bằng Tree-sitter và không cần framework, nên thiếu framework không làm nó dừng. Knowledge base giữ việc liên kết bằng compiler và báo phần còn thiếu. Thay đổi này chưa được so sánh khi chạy thật.
