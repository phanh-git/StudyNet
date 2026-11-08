package com.gr1.studynet_backend.dto;

import lombok.AllArgsConstructor;
import lombok.Data;

import java.util.List;

@Data
@AllArgsConstructor
public class FeedPageResponse {
    private List<FeedPostResponse> items;
    private String nextCursor;
    private boolean hasMore;
}
