package com.my.food_ad_check.service;

import com.my.food_ad_check.entity.User;
import com.my.food_ad_check.repository.InspectionRecordRepository;
import com.my.food_ad_check.repository.UserRepository;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

@Service
public class InspectionReportService {
    private final InspectionRecordRepository records;
    private final UserRepository users;

    public InspectionReportService(InspectionRecordRepository records, UserRepository users) {
        this.records = records;
        this.users = users;
    }

    public String report(Long userId, Long jobId) {
        var record=records.findByIdAndUserId(jobId,userId)
                .orElseThrow(()->new ResponseStatusException(HttpStatus.NOT_FOUND,"검수 기록을 찾을 수 없습니다."));
        if (!"DONE".equals(record.getStatus()))
            throw new ResponseStatusException(HttpStatus.CONFLICT,"완료된 검사만 리포트로 제공할 수 있습니다.");
        // The company name is optional at signup, so a missing value is printed as "기록 없음"
        String companyName = users.findById(userId).map(User::getCompanyName).orElse(null);
        return InspectionReportRenderer.render(record, companyName);
    }
}
