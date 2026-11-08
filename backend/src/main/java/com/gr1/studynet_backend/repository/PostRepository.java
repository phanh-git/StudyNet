package com.gr1.studynet_backend.repository;

import com.gr1.studynet_backend.model.Post;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.util.List;

@Repository
public interface PostRepository extends JpaRepository<Post, Long> {
    
    // 1. Lấy bài viết cho Newsfeed chung
    @Query("SELECT p FROM Post p ORDER BY p.createdAt DESC")
    List<Post> findPublicPostsForNewsfeed();

    // 2. FILTER: Lọc bài viết theo môn học từ trang chủ
    @Query("SELECT p FROM Post p LEFT JOIN p.subject s WHERE s.id = :subjectId ORDER BY p.createdAt DESC")
    List<Post> filterPublicPostsBySubject(@Param("subjectId") Long subjectId);

    @Query("SELECT p FROM Post p LEFT JOIN p.subject s WHERE (:subjectId IS NULL OR s.id = :subjectId) AND (:type IS NULL OR p.type = :type) ORDER BY p.createdAt DESC")
    List<Post> findFilteredPublicPosts(@Param("subjectId") Long subjectId, @Param("type") String type);

    @Query("""
        SELECT p
        FROM Post p
        JOIN p.group g
        JOIN GroupMember gm ON gm.group = g
        LEFT JOIN p.subject s
        WHERE gm.user.id = :userId
          AND gm.membershipStatus = 'APPROVED'
          AND (:subjectId IS NULL OR s.id = :subjectId)
          AND (:type IS NULL OR p.type = :type)
        ORDER BY p.createdAt DESC
        """)
    List<Post> findFeedPostsForUser(@Param("userId") Long userId, @Param("subjectId") Long subjectId, @Param("type") String type);

    String FEED_FILTER = """
        FROM Post p
        LEFT JOIN p.subject s
        WHERE p.group IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM GroupMember gm
              WHERE gm.group = p.group
                AND gm.user.id = :userId
                AND gm.membershipStatus = 'APPROVED'
          )
          AND (:subjectId IS NULL OR s.id = :subjectId)
          AND (:type IS NULL OR p.type = :type)
          AND (:bookmarkedOnly = false OR EXISTS (
              SELECT 1 FROM Bookmark b WHERE b.post = p AND b.user.id = :userId
          ))
          AND (:keyword = '' OR LOWER(COALESCE(p.content, '')) LIKE CONCAT('%', :keyword, '%') ESCAPE '!'
              OR LOWER(p.user.fullName) LIKE CONCAT('%', :keyword, '%') ESCAPE '!'
              OR LOWER(COALESCE(p.group.name, '')) LIKE CONCAT('%', :keyword, '%') ESCAPE '!'
              OR LOWER(COALESCE(s.name, '')) LIKE CONCAT('%', :keyword, '%') ESCAPE '!'
              OR LOWER(COALESCE(p.fileName, '')) LIKE CONCAT('%', :keyword, '%') ESCAPE '!')
        """;

    String TRENDING_SCORE = """
        ((SELECT COUNT(r) FROM Reaction r WHERE r.post = p)
         + (SELECT COUNT(c) FROM Comment c WHERE c.post = p))
        """;

    // Feed mới nhất, phân trang cursor theo id (id tăng dần theo thời gian tạo)
    @Query("SELECT p " + FEED_FILTER + " AND (:cursorId IS NULL OR p.id < :cursorId) ORDER BY p.id DESC")
    List<Post> findLatestFeedPage(
        @Param("userId") Long userId,
        @Param("subjectId") Long subjectId,
        @Param("type") String type,
        @Param("keyword") String keyword,
        @Param("bookmarkedOnly") boolean bookmarkedOnly,
        @Param("cursorId") Long cursorId,
        Pageable pageable
    );

    // Feed trending (reaction + comment), keyset theo (score, id)
    @Query("SELECT p " + FEED_FILTER
        + " AND (:cursorId IS NULL OR " + TRENDING_SCORE + " < :cursorScore"
        + " OR (" + TRENDING_SCORE + " = :cursorScore AND p.id < :cursorId))"
        + " ORDER BY " + TRENDING_SCORE + " DESC, p.id DESC")
    List<Post> findTrendingFeedPage(
        @Param("userId") Long userId,
        @Param("subjectId") Long subjectId,
        @Param("type") String type,
        @Param("keyword") String keyword,
        @Param("bookmarkedOnly") boolean bookmarkedOnly,
        @Param("cursorScore") Long cursorScore,
        @Param("cursorId") Long cursorId,
        Pageable pageable
    );

    // 3. Lấy toàn bộ bài viết bên trong một nhóm cụ thể (Dùng khi click hẳn vào trong nhóm đó)
    List<Post> findByGroupIdOrderByCreatedAtDesc(Long groupId);

    long countByGroupId(Long groupId);

    long countByUserId(Long userId);

    List<Post> findByUserIdOrderByCreatedAtDesc(Long userId);

    List<Post> findByGroupId(Long groupId);

    void deleteByGroupId(Long groupId);
}
