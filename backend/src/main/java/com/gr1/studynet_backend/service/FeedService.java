package com.gr1.studynet_backend.service;

import com.gr1.studynet_backend.dto.CreateGroupRequest;
import com.gr1.studynet_backend.dto.CreatePostRequest;
import com.gr1.studynet_backend.dto.CommentRequest;
import com.gr1.studynet_backend.dto.CommentResponse;
import com.gr1.studynet_backend.dto.BookmarkResponse;
import com.gr1.studynet_backend.dto.FeedPageResponse;
import com.gr1.studynet_backend.dto.FeedPostResponse;
import com.gr1.studynet_backend.dto.GroupDetailResponse;
import com.gr1.studynet_backend.dto.GroupMemberResponse;
import com.gr1.studynet_backend.dto.GroupPageResponse;
import com.gr1.studynet_backend.dto.GroupResponse;
import com.gr1.studynet_backend.dto.NotificationResponse;
import com.gr1.studynet_backend.dto.ReactionRequest;
import com.gr1.studynet_backend.dto.ReactionSummaryResponse;
import com.gr1.studynet_backend.dto.UpdatePostRequest;
import com.gr1.studynet_backend.model.Bookmark;
import com.gr1.studynet_backend.model.Comment;
import com.gr1.studynet_backend.model.Group;
import com.gr1.studynet_backend.model.GroupMember;
import com.gr1.studynet_backend.model.Notification;
import com.gr1.studynet_backend.model.Post;
import com.gr1.studynet_backend.model.Reaction;
import com.gr1.studynet_backend.model.Subject;
import com.gr1.studynet_backend.model.User;
import com.gr1.studynet_backend.repository.BookmarkRepository;
import com.gr1.studynet_backend.repository.CommentRepository;
import com.gr1.studynet_backend.repository.GroupMemberRepository;
import com.gr1.studynet_backend.repository.GroupRepository;
import com.gr1.studynet_backend.repository.NotificationRepository;
import com.gr1.studynet_backend.repository.PostRepository;
import com.gr1.studynet_backend.repository.ReactionRepository;
import com.gr1.studynet_backend.repository.SubjectRepository;
import com.gr1.studynet_backend.repository.UserRepository;
import com.gr1.studynet_backend.controller.ApiException;
import com.gr1.studynet_backend.outbox.RagOutboxPublisher;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.data.domain.Pageable;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.stereotype.Service;

import java.text.Normalizer;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
public class FeedService {
    private static final Set<String> IMPORTANT_NOTIFICATION_TYPES = Set.of(
        "GROUP_REQUEST",
        "GROUP_REQUEST_APPROVED",
        "GROUP_REQUEST_REJECTED"
    );

    private static final int MAX_FEED_PAGE_SIZE = 50;

    private final SubjectRepository subjectRepository;
    private final PostRepository postRepository;
    private final GroupMemberRepository groupMemberRepository;
    private final GroupRepository groupRepository;
    private final NotificationRepository notificationRepository;
    private final ReactionRepository reactionRepository;
    private final CommentRepository commentRepository;
    private final BookmarkRepository bookmarkRepository;
    private final UserRepository userRepository;
    private final CurrentUserService currentUserService;
    private final RagOutboxPublisher ragOutboxPublisher;

    public List<Subject> getSubjects() {
        return subjectRepository.findAll();
    }

    public FeedPageResponse getFeed(
        Long subjectId,
        String keyword,
        String type,
        String sortBy,
        boolean bookmarkedOnly,
        String cursor,
        int size
    ) {
        Long currentUserId = currentUserService.getCurrentUserId();

        String normalizedType = normalizeNullable(type);
        String normalizedKeyword = escapeLike(keyword == null ? "" : keyword.trim().toLowerCase(Locale.ROOT));
        int safeSize = Math.min(Math.max(1, size), MAX_FEED_PAGE_SIZE);
        boolean trending = "TRENDING".equalsIgnoreCase(sortBy);
        Pageable pageable = PageRequest.of(0, safeSize + 1);

        List<Post> posts;
        if (trending) {
            long[] position = parseCursor(cursor, 2);
            posts = postRepository.findTrendingFeedPage(
                currentUserId, subjectId, normalizedType, normalizedKeyword, bookmarkedOnly,
                position == null ? null : position[0], position == null ? null : position[1], pageable
            );
        } else {
            long[] position = parseCursor(cursor, 1);
            posts = postRepository.findLatestFeedPage(
                currentUserId, subjectId, normalizedType, normalizedKeyword, bookmarkedOnly,
                position == null ? null : position[0], pageable
            );
        }

        boolean hasMore = posts.size() > safeSize;
        List<FeedPostResponse> items = posts.stream()
            .limit(safeSize)
            .map(post -> mapPost(post, currentUserId))
            .toList();

        String nextCursor = null;
        if (hasMore && !items.isEmpty()) {
            FeedPostResponse last = items.get(items.size() - 1);
            nextCursor = trending
                ? (last.getReactionCount() + last.getCommentCount()) + ":" + last.getId()
                : String.valueOf(last.getId());
        }

        return new FeedPageResponse(items, nextCursor, hasMore);
    }

    @Transactional
    public BookmarkResponse toggleBookmark(Long postId) {
        Long userId = currentUserService.getCurrentUserId();
        Post post = postRepository.findById(postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bài viết."));

        Bookmark existing = bookmarkRepository.findByPostIdAndUserId(postId, userId).orElse(null);
        if (existing != null) {
            bookmarkRepository.delete(existing);
            return new BookmarkResponse(false);
        }

        validateApprovedGroupMembership(post, userId, "lưu bài viết này");

        Bookmark bookmark = new Bookmark();
        bookmark.setPost(post);
        bookmark.setUser(userRepository.findById(userId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy người dùng.")));
        bookmarkRepository.save(bookmark);
        return new BookmarkResponse(true);
    }

    public List<GroupResponse> getUserGroups() {
        Long currentUserId = currentUserService.getCurrentUserId();
        return groupMemberRepository.findByUserIdAndMembershipStatus(currentUserId, "APPROVED").stream()
            .map(member -> mapGroup(member.getGroup(), currentUserId, member.getRole()))
            .toList();
    }

    public long getUnreadNotificationCount() {
        return notificationRepository.findByReceiverIdOrderByCreatedAtDesc(currentUserService.getCurrentUserId()).stream()
            .filter(notification -> !Boolean.TRUE.equals(notification.getIsRead()))
            .filter(notification -> IMPORTANT_NOTIFICATION_TYPES.contains(notification.getType()))
            .count();
    }

    public GroupPageResponse getAllGroups(Long subjectId, String keyword, int page, int size) {
        Long currentUserId = currentUserService.getCurrentUserId();
        List<Group> groups = subjectId != null
            ? groupRepository.findBySubjectId(subjectId)
            : groupRepository.findAll();

        String normalizedKeyword = keyword == null ? "" : keyword.trim().toLowerCase(Locale.ROOT);

        List<GroupResponse> filteredGroups = groups.stream()
            .filter(group -> normalizedKeyword.isBlank()
                || contains(group.getName(), normalizedKeyword)
                || contains(group.getDescription(), normalizedKeyword)
                || (group.getSubject() != null && contains(group.getSubject().getName(), normalizedKeyword)))
            .map(group -> mapGroup(group, currentUserId, null))
            .toList();

        int safeSize = Math.max(1, size);
        int safePage = Math.max(1, page);
        int totalItems = filteredGroups.size();
        int totalPages = Math.max(1, (int) Math.ceil((double) totalItems / safeSize));
        int boundedPage = Math.min(safePage, totalPages);
        int fromIndex = Math.min((boundedPage - 1) * safeSize, totalItems);
        int toIndex = Math.min(fromIndex + safeSize, totalItems);
        long joinedCount = filteredGroups.stream().filter(GroupResponse::isJoined).count();

        return new GroupPageResponse(
            filteredGroups.subList(fromIndex, toIndex),
            boundedPage,
            safeSize,
            totalPages,
            totalItems,
            joinedCount
        );
    }

    @Transactional
    public GroupResponse createGroup(CreateGroupRequest request) {
        User creator = userRepository.findById(currentUserService.getCurrentUserId())
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy người tạo nhóm."));
        Subject subject = resolveSubject(request.getSubjectId(), request.getCustomSubjectName());

        Group group = new Group();
        group.setName(request.getName().trim());
        group.setDescription(request.getDescription().trim());
        group.setCreator(creator);
        group.setSubject(subject);

        Group savedGroup = groupRepository.save(group);

        GroupMember member = new GroupMember();
        member.setGroup(savedGroup);
        member.setUser(creator);
        member.setRole("GROUP_ADMIN");
        groupMemberRepository.save(member);

        return mapGroup(savedGroup, creator.getId(), "GROUP_ADMIN");
    }

    @Transactional
    public GroupResponse joinGroup(Long groupId) {
        Long userId = currentUserService.getCurrentUserId();
        Group group = groupRepository.findById(groupId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy nhóm."));
        User user = userRepository.findById(userId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy người dùng."));

        GroupMember existing = groupMemberRepository.findByUserIdAndGroupId(userId, groupId).orElse(null);
        if (existing == null) {
            GroupMember member = new GroupMember();
            member.setGroup(group);
            member.setUser(user);
            member.setRole("MEMBER");
            member.setMembershipStatus("PENDING");
            groupMemberRepository.save(member);
            notifyGroupAdminsAboutJoinRequest(group, user);
        }

        return mapGroup(group, userId, existing != null ? existing.getRole() : "MEMBER");
    }

    @Transactional
    public GroupResponse cancelJoinRequest(Long groupId) {
        Long userId = currentUserService.getCurrentUserId();
        Group group = groupRepository.findById(groupId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy nhóm."));
        GroupMember membership = groupMemberRepository.findByUserIdAndGroupId(userId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Bạn chưa gửi yêu cầu tham gia nhóm này."));

        if (!"PENDING".equalsIgnoreCase(membership.getMembershipStatus())) {
            throw new IllegalArgumentException("Chỉ có thể hủy yêu cầu đang chờ duyệt.");
        }

        removePendingJoinNotifications(group, userId);
        groupMemberRepository.delete(membership);
        return mapGroup(group, userId, null);
    }

    @Transactional
    public void leaveGroup(Long groupId) {
        Long userId = currentUserService.getCurrentUserId();
        GroupMember membership = groupMemberRepository.findByUserIdAndGroupId(userId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Bạn chưa tham gia nhóm này."));

        if ("GROUP_ADMIN".equalsIgnoreCase(membership.getRole())) {
            throw new IllegalArgumentException("Trưởng nhóm không thể rời nhóm. Hãy xóa nhóm nếu bạn muốn kết thúc nhóm này.");
        }

        groupMemberRepository.delete(membership);
    }

    @Transactional
    public void deleteGroup(Long groupId) {
        Long userId = currentUserService.getCurrentUserId();
        Group group = groupRepository.findById(groupId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy nhóm."));
        GroupMember membership = groupMemberRepository.findByUserIdAndGroupId(userId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Bạn không có quyền xóa nhóm này."));

        if (!"GROUP_ADMIN".equalsIgnoreCase(membership.getRole())) {
            throw new IllegalArgumentException("Chỉ admin nhóm mới có thể xóa nhóm.");
        }

        List<Long> postIds = postRepository.findByGroupId(groupId).stream()
            .map(Post::getId)
            .toList();

        if (!postIds.isEmpty()) {
            reactionRepository.deleteByPostIdIn(postIds);
            commentRepository.deleteByPostIdIn(postIds);
            bookmarkRepository.deleteByPostIdIn(postIds);
            postRepository.deleteByGroupId(groupId);
        }

        groupMemberRepository.deleteByGroupId(groupId);
        groupRepository.delete(group);
        ragOutboxPublisher.groupDeleted(groupId, postIds);
    }

    public GroupDetailResponse getGroupDetail(Long groupId) {
        Long userId = currentUserService.getCurrentUserId();
        Group group = groupRepository.findById(groupId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy nhóm."));

        // Plan §12.2: chỉ thành viên APPROVED mới thấy bài viết; danh sách chờ duyệt chỉ dành cho GROUP_ADMIN.
        GroupMember viewerMembership = groupMemberRepository.findByUserIdAndGroupId(userId, groupId).orElse(null);
        boolean viewerApproved = viewerMembership != null
            && "APPROVED".equalsIgnoreCase(viewerMembership.getMembershipStatus());
        boolean viewerIsAdmin = viewerApproved && "GROUP_ADMIN".equalsIgnoreCase(viewerMembership.getRole());

        List<GroupMemberResponse> members = groupMemberRepository.findByGroupIdAndMembershipStatus(groupId, "APPROVED").stream()
            .map(member -> new GroupMemberResponse(
                member.getUser().getId(),
                member.getUser().getFullName(),
                member.getUser().getSchool(),
                member.getRole(),
                member.getMembershipStatus()
            ))
            .toList();

        List<GroupMemberResponse> pendingMembers = !viewerIsAdmin ? List.of()
            : groupMemberRepository.findByGroupIdAndMembershipStatus(groupId, "PENDING").stream()
            .map(member -> new GroupMemberResponse(
                member.getUser().getId(),
                member.getUser().getFullName(),
                member.getUser().getSchool(),
                member.getRole(),
                member.getMembershipStatus()
            ))
            .toList();

        List<FeedPostResponse> posts = !viewerApproved ? List.of()
            : postRepository.findByGroupIdOrderByCreatedAtDesc(groupId).stream()
            .map(post -> mapPost(post, userId))
            .toList();

        return new GroupDetailResponse(
            mapGroup(group, userId, null),
            members,
            pendingMembers,
            posts
        );
    }

    @Transactional
    public void approveGroupMember(Long groupId, Long targetUserId) {
        Long adminUserId = currentUserService.getCurrentUserId();
        GroupMember adminMembership = groupMemberRepository.findByUserIdAndGroupId(adminUserId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Bạn không có quyền duyệt thành viên nhóm này."));
        if (!"GROUP_ADMIN".equalsIgnoreCase(adminMembership.getRole())) {
            throw new IllegalArgumentException("Chỉ admin nhóm mới có thể duyệt thành viên.");
        }

        GroupMember pendingMembership = groupMemberRepository.findByUserIdAndGroupId(targetUserId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy yêu cầu tham gia nhóm."));
        if (!"PENDING".equalsIgnoreCase(pendingMembership.getMembershipStatus())) {
            throw new IllegalArgumentException("Yêu cầu này không còn ở trạng thái chờ duyệt.");
        }

        pendingMembership.setMembershipStatus("APPROVED");
        pendingMembership.setRole("MEMBER");
        groupMemberRepository.save(pendingMembership);

        Notification notification = createNotification(
            pendingMembership.getUser(),
            adminMembership.getUser(),
            "GROUP_REQUEST_APPROVED",
            "Yêu cầu tham gia nhóm " + pendingMembership.getGroup().getName() + " của bạn đã được duyệt."
        );
        notificationRepository.save(notification);
    }

    @Transactional
    public void rejectGroupMember(Long groupId, Long targetUserId, String reason) {
        Long adminUserId = currentUserService.getCurrentUserId();
        GroupMember adminMembership = groupMemberRepository.findByUserIdAndGroupId(adminUserId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Bạn không có quyền từ chối thành viên nhóm này."));
        if (!"GROUP_ADMIN".equalsIgnoreCase(adminMembership.getRole())) {
            throw new IllegalArgumentException("Chỉ admin nhóm mới có thể từ chối thành viên.");
        }

        GroupMember pendingMembership = groupMemberRepository.findByUserIdAndGroupId(targetUserId, groupId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy yêu cầu tham gia nhóm."));
        if (!"PENDING".equalsIgnoreCase(pendingMembership.getMembershipStatus())) {
            throw new IllegalArgumentException("Yêu cầu này không còn ở trạng thái chờ duyệt.");
        }

        Notification notification = createNotification(
            pendingMembership.getUser(),
            adminMembership.getUser(),
            "GROUP_REQUEST_REJECTED",
            "Yêu cầu tham gia nhóm " + pendingMembership.getGroup().getName() + " của bạn đã bị từ chối. Lý do: " + reason.trim()
        );
        notificationRepository.save(notification);
        groupMemberRepository.delete(pendingMembership);
    }

    @Transactional
    public FeedPostResponse createPost(CreatePostRequest request) {
        User user = userRepository.findById(currentUserService.getCurrentUserId())
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy người dùng."));

        boolean hasContent = request.getContent() != null && !request.getContent().trim().isBlank();
        boolean hasAttachment = request.getFileUrl() != null && !request.getFileUrl().trim().isBlank();
        if (!hasContent && !hasAttachment) {
            throw new IllegalArgumentException("Bài viết cần có nội dung hoặc ít nhất một tệp đính kèm.");
        }

        Post post = new Post();
        post.setContent(hasContent ? request.getContent().trim() : null);
        post.setFileUrl(request.getFileUrl());
        post.setFileName(request.getFileName());
        post.setFileType(request.getFileType());
        post.setType(request.getType().trim().toUpperCase(Locale.ROOT));
        post.setUser(user);

        if (request.getGroupId() != null) {
            Group group = groupRepository.findById(request.getGroupId())
                .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy nhóm."));
            GroupMember membership = groupMemberRepository.findByUserIdAndGroupId(user.getId(), group.getId()).orElse(null);
            if (membership == null || !"APPROVED".equalsIgnoreCase(membership.getMembershipStatus())) {
                throw new IllegalArgumentException("Bạn cần là thành viên của nhóm để đăng bài.");
            }
            post.setGroup(group);
            if (request.getSubjectId() == null && group.getSubject() != null) {
                post.setSubject(group.getSubject());
            }
        }

        if (request.getSubjectId() != null) {
            Subject subject = subjectRepository.findById(request.getSubjectId())
                .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy môn học."));
            post.setSubject(subject);
        }

        Post savedPost = postRepository.save(post);
        ragOutboxPublisher.postUpserted(savedPost.getId());
        return mapPost(savedPost, user.getId());
    }

    @Transactional
    public FeedPostResponse updatePost(Long postId, UpdatePostRequest request) {
        Long currentUserId = currentUserService.getCurrentUserId();
        Post post = postRepository.findById(postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bài viết."));

        if (!post.getUser().getId().equals(currentUserId)) {
            throw new IllegalArgumentException("Chỉ người đăng mới có thể chỉnh sửa bài viết này.");
        }

        boolean hasContent = request.getContent() != null && !request.getContent().trim().isBlank();
        boolean hasAttachment = request.getFileUrl() != null && !request.getFileUrl().trim().isBlank();
        if (!hasContent && !hasAttachment) {
            throw new IllegalArgumentException("Bài viết cần có nội dung hoặc ít nhất một tệp đính kèm.");
        }

        post.setContent(hasContent ? request.getContent().trim() : null);
        post.setFileUrl(hasAttachment ? request.getFileUrl() : null);
        post.setFileName(hasAttachment ? request.getFileName() : null);
        post.setFileType(hasAttachment ? request.getFileType() : null);
        post.setType(request.getType().trim().toUpperCase(Locale.ROOT));

        Post savedPost = postRepository.save(post);
        ragOutboxPublisher.postUpserted(savedPost.getId());
        return mapPost(savedPost, currentUserId);
    }

    public List<NotificationResponse> getNotifications() {
        return notificationRepository.findByReceiverIdOrderByCreatedAtDesc(currentUserService.getCurrentUserId()).stream()
            .filter(notification -> IMPORTANT_NOTIFICATION_TYPES.contains(notification.getType()))
            .map(notification -> new NotificationResponse(
                notification.getId(),
                notification.getType(),
                notification.getMessage(),
                notification.getSender() != null ? notification.getSender().getFullName() : null,
                notification.getIsRead(),
                notification.getCreatedAt()
            ))
            .toList();
    }

    @Transactional
    public void markNotificationAsRead(Long notificationId) {
        Notification notification = notificationRepository.findByIdAndReceiverId(notificationId, currentUserService.getCurrentUserId())
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy thông báo."));
        notification.setIsRead(true);
        notificationRepository.save(notification);
    }

    public List<FeedPostResponse> getPostsByUser(Long userId) {
        Long viewerUserId = currentUserService.getCurrentUserId();
        // Plan §12.2: bài trong nhóm chỉ hiện nếu người xem là thành viên APPROVED của nhóm đó
        // (người xem luôn thấy bài của chính mình; bài cá nhân không thuộc nhóm vẫn hiển thị).
        Set<Long> viewerGroupIds = groupMemberRepository.findByUserIdAndMembershipStatus(viewerUserId, "APPROVED").stream()
            .map(member -> member.getGroup().getId())
            .collect(Collectors.toSet());
        boolean ownProfile = viewerUserId.equals(userId);
        return postRepository.findByUserIdOrderByCreatedAtDesc(userId).stream()
            .filter(post -> ownProfile || post.getGroup() == null || viewerGroupIds.contains(post.getGroup().getId()))
            .map(post -> mapPost(post, viewerUserId))
            .toList();
    }

    public ReactionSummaryResponse reactToPost(Long postId, ReactionRequest request) {
        Post post = postRepository.findById(postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bài viết."));
        User user = userRepository.findById(currentUserService.getCurrentUserId())
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy người dùng."));

        validateApprovedGroupMembership(post, user.getId(), "thả cảm xúc vào bài viết này");

        String normalizedType = request.getType().trim().toUpperCase(Locale.ROOT);
        Reaction existing = reactionRepository.findByPostIdAndUserId(postId, user.getId()).orElse(null);

        if (existing != null && normalizedType.equals(existing.getType())) {
            reactionRepository.delete(existing);
        } else if (existing != null) {
            existing.setType(normalizedType);
            reactionRepository.save(existing);
        } else {
            Reaction reaction = new Reaction();
            reaction.setPost(post);
            reaction.setUser(user);
            reaction.setType(normalizedType);
            reactionRepository.save(reaction);
        }

        return new ReactionSummaryResponse(
            reactionRepository.countByPostId(postId),
            reactionRepository.findByPostIdAndUserId(postId, user.getId()).map(Reaction::getType).orElse(null)
        );
    }

    @Transactional
    public void deletePost(Long postId) {
        Long userId = currentUserService.getCurrentUserId();
        Post post = postRepository.findById(postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bài viết."));

        if (!post.getUser().getId().equals(userId)) {
            throw new IllegalArgumentException("Chỉ người đăng mới có thể xóa bài viết này.");
        }

        reactionRepository.deleteByPostIdIn(List.of(postId));
        commentRepository.deleteByPostIdIn(List.of(postId));
        bookmarkRepository.deleteByPostIdIn(List.of(postId));
        postRepository.delete(post);
        ragOutboxPublisher.postDeleted(postId);
    }

    public List<CommentResponse> getCommentsByPost(Long postId) {
        Post post = postRepository.findById(postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bài viết."));
        // Plan §12.2: chỉ thành viên APPROVED của nhóm mới xem được bình luận.
        if (post.getGroup() != null && !isApprovedMember(post.getGroup().getId(), currentUserService.getCurrentUserId())) {
            throw new ApiException(HttpStatus.FORBIDDEN, "NOT_GROUP_MEMBER", "Bạn cần được duyệt vào nhóm để xem bình luận.");
        }
        return commentRepository.findByPostIdOrderByCreatedAtAsc(postId).stream()
            .map(comment -> new CommentResponse(
                comment.getId(),
                comment.getUser().getId(),
                comment.getContent(),
                comment.getUser().getFullName(),
                comment.getUser().getSchool(),
                comment.getCreatedAt()
            ))
            .toList();
    }

    @Transactional  // để event outbox commit cùng comment (plan §6.2)
    public CommentResponse addComment(Long postId, CommentRequest request) {
        Post post = postRepository.findById(postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bài viết."));
        User user = userRepository.findById(currentUserService.getCurrentUserId())
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy người dùng."));

        validateApprovedGroupMembership(post, user.getId(), "bình luận bài viết này");

        Comment comment = new Comment();
        comment.setPost(post);
        comment.setUser(user);
        comment.setContent(request.getContent().trim());

        Comment savedComment = commentRepository.save(comment);
        ragOutboxPublisher.commentUpserted(savedComment.getId(), postId);

        return new CommentResponse(
            savedComment.getId(),
            savedComment.getUser().getId(),
            savedComment.getContent(),
            savedComment.getUser().getFullName(),
            savedComment.getUser().getSchool(),
            savedComment.getCreatedAt()
        );
    }

    @Transactional
    public void deleteComment(Long postId, Long commentId) {
        Long userId = currentUserService.getCurrentUserId();
        Comment comment = commentRepository.findByIdAndPostId(commentId, postId)
            .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy bình luận."));

        if (!comment.getUser().getId().equals(userId)) {
            throw new IllegalArgumentException("Chỉ người viết mới có thể xóa bình luận này.");
        }

        commentRepository.delete(comment);
        ragOutboxPublisher.commentDeleted(commentId, postId);
    }

    /** Dùng cho chat: kiểm tra sớm scope GROUP (plan §12.1 S4). */
    public boolean isApprovedMember(Long groupId, Long userId) {
        return groupMemberRepository.findByUserIdAndGroupId(userId, groupId)
            .map(member -> "APPROVED".equalsIgnoreCase(member.getMembershipStatus()))
            .orElse(false);
    }

    private long[] parseCursor(String cursor, int parts) {
        if (cursor == null || cursor.isBlank()) {
            return null;
        }
        String[] tokens = cursor.split(":");
        if (tokens.length != parts) {
            throw new IllegalArgumentException("Cursor không hợp lệ.");
        }
        try {
            long[] values = new long[parts];
            for (int i = 0; i < parts; i++) {
                values[i] = Long.parseLong(tokens[i]);
            }
            return values;
        } catch (NumberFormatException exception) {
            throw new IllegalArgumentException("Cursor không hợp lệ.");
        }
    }

    private String escapeLike(String value) {
        return value.replace("!", "!!").replace("%", "!%").replace("_", "!_");
    }

    private boolean contains(String source, String keyword) {
        return source != null && source.toLowerCase(Locale.ROOT).contains(keyword);
    }

    private String normalizeNullable(String value) {
        if (value == null || value.isBlank() || "ALL".equalsIgnoreCase(value)) {
            return null;
        }
        return value.trim().toUpperCase(Locale.ROOT);
    }

    private void notifyGroupAdminsAboutJoinRequest(Group group, User requester) {
        List<GroupMember> adminMembers = groupMemberRepository.findByGroupIdAndMembershipStatus(group.getId(), "APPROVED").stream()
            .filter(member -> "GROUP_ADMIN".equalsIgnoreCase(member.getRole()))
            .toList();

        if (adminMembers.isEmpty()) {
            return;
        }

        String message = requester.getFullName() + " vừa gửi yêu cầu tham gia nhóm " + group.getName() + ".";

        List<Notification> notifications = adminMembers.stream()
            .map(member -> createNotification(member.getUser(), requester, "GROUP_REQUEST", message))
            .toList();

        notificationRepository.saveAll(notifications);
    }

    private void removePendingJoinNotifications(Group group, Long requesterUserId) {
        List<Long> adminIds = groupMemberRepository.findByGroupIdAndMembershipStatus(group.getId(), "APPROVED").stream()
            .filter(member -> "GROUP_ADMIN".equalsIgnoreCase(member.getRole()))
            .map(member -> member.getUser().getId())
            .toList();

        if (adminIds.isEmpty()) {
            return;
        }

        notificationRepository.deleteBySenderIdAndReceiverIdInAndType(requesterUserId, adminIds, "GROUP_REQUEST");
    }

    private void validateApprovedGroupMembership(Post post, Long userId, String action) {
        if (post.getGroup() == null) {
            return;
        }

        GroupMember membership = groupMemberRepository.findByUserIdAndGroupId(userId, post.getGroup().getId()).orElse(null);
        if (membership == null || !"APPROVED".equalsIgnoreCase(membership.getMembershipStatus())) {
            throw new IllegalArgumentException("Bạn cần được duyệt vào nhóm để " + action + ".");
        }
    }

    private Notification createNotification(User receiver, User sender, String type, String message) {
        Notification notification = new Notification();
        notification.setReceiver(receiver);
        notification.setSender(sender);
        notification.setType(type);
        notification.setMessage(message);
        notification.setIsRead(false);
        return notification;
    }

    private Subject resolveSubject(Long subjectId, String customSubjectName) {
        if (subjectId != null) {
            return subjectRepository.findById(subjectId)
                .orElseThrow(() -> new IllegalArgumentException("Không tìm thấy môn học."));
        }

        if (customSubjectName == null || customSubjectName.isBlank()) {
            throw new IllegalArgumentException("Vui lòng chọn hoặc nhập môn học.");
        }

        String normalizedName = customSubjectName.trim();
        return subjectRepository.findByNameIgnoreCase(normalizedName)
            .orElseGet(() -> subjectRepository.save(createCustomSubject(normalizedName)));
    }

    private Subject createCustomSubject(String subjectName) {
        Subject subject = new Subject();
        subject.setName(subjectName);
        subject.setCode(generateSubjectCode(subjectName));
        return subject;
    }

    private String generateSubjectCode(String subjectName) {
        String normalized = Normalizer.normalize(subjectName, Normalizer.Form.NFD)
            .replaceAll("\\p{M}+", "")
            .replaceAll("[^A-Za-z0-9]+", "_")
            .replaceAll("^_+|_+$", "")
            .toUpperCase(Locale.ROOT);

        String baseCode = normalized.isBlank() ? "SUBJECT" : normalized;
        String candidate = baseCode.substring(0, Math.min(baseCode.length(), 60));
        int suffix = 1;

        while (subjectRepository.existsByCodeIgnoreCase(candidate)) {
            String suffixValue = "_" + suffix++;
            int availableLength = Math.max(1, 60 - suffixValue.length());
            candidate = baseCode.substring(0, Math.min(baseCode.length(), availableLength)) + suffixValue;
        }

        return candidate;
    }

    private GroupResponse mapGroup(Group group, Long userId, String fallbackRole) {
        GroupMember membership = userId != null
            ? groupMemberRepository.findByUserIdAndGroupId(userId, group.getId()).orElse(null)
            : null;

        String role = membership != null ? membership.getRole() : fallbackRole;
        boolean joined = membership != null && "APPROVED".equalsIgnoreCase(membership.getMembershipStatus());
        boolean pending = membership != null && "PENDING".equalsIgnoreCase(membership.getMembershipStatus());

        return new GroupResponse(
            group.getId(),
            group.getName(),
            group.getDescription(),
            role,
            group.getSubject() != null ? group.getSubject().getName() : null,
            group.getSubject() != null ? group.getSubject().getId() : null,
            groupMemberRepository.countByGroupIdAndMembershipStatus(group.getId(), "APPROVED"),
            postRepository.countByGroupId(group.getId()),
            joined,
            pending
        );
    }

    private FeedPostResponse mapPost(Post post, Long currentUserId) {
        return FeedPostResponse.builder()
            .id(post.getId())
            .authorId(post.getUser().getId())
            .content(post.getContent())
            .fileUrl(post.getFileUrl())
            .fileName(post.getFileName())
            .fileType(post.getFileType())
            .type(post.getType())
            .createdAt(post.getCreatedAt())
            .authorName(post.getUser().getFullName())
            .authorEmail(post.getUser().getEmail())
            .authorSchool(post.getUser().getSchool())
            .groupName(post.getGroup() != null ? post.getGroup().getName() : null)
            .subjectName(post.getSubject() != null ? post.getSubject().getName() : null)
            .reactionCount(reactionRepository.countByPostId(post.getId()))
            .commentCount(commentRepository.findByPostIdOrderByCreatedAtAsc(post.getId()).size())
            .currentUserReaction(currentUserId != null
                ? reactionRepository.findByPostIdAndUserId(post.getId(), currentUserId).map(Reaction::getType).orElse(null)
                : null)
            .bookmarked(currentUserId != null && bookmarkRepository.existsByPostIdAndUserId(post.getId(), currentUserId))
            .build();
    }
}
