package com.my.food_ad_check.controller;

import com.my.food_ad_check.service.NotificationEmailPreferences;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.util.HtmlUtils;

@RestController
public class NotificationEmailController {
    private final NotificationEmailPreferences preferences;
    private final String publicWeb;
    public record PreferenceRequest(@NotNull Boolean enabled) { }
    public NotificationEmailController(NotificationEmailPreferences preferences,
            @Value("${notification-email.public-web-url:http://127.0.0.1:5173}") String publicWeb) {
        this.preferences=preferences;this.publicWeb=publicWeb;
    }

    @GetMapping("/api/notification-email")
    public NotificationEmailPreferences.Settings settings(@AuthenticationPrincipal Jwt jwt) {
        return preferences.get(Long.valueOf(jwt.getSubject()));
    }
    @PutMapping("/api/notification-email")
    public NotificationEmailPreferences.Settings update(@AuthenticationPrincipal Jwt jwt, @Valid @RequestBody PreferenceRequest body) {
        return preferences.setEnabled(Long.valueOf(jwt.getSubject()),body.enabled());
    }
    @PostMapping("/api/notification-email/verification")
    public ResponseEntity<Void> request(@AuthenticationPrincipal Jwt jwt) {
        preferences.requestVerification(Long.valueOf(jwt.getSubject()));
        return ResponseEntity.accepted().build();
    }

    @GetMapping(value="/email/settings",produces="text/html;charset=UTF-8")
    public ResponseEntity<String> settingsPage() throws IOException { return appPage(null); }
    @GetMapping(value="/email/notifications/{id}",produces="text/html;charset=UTF-8")
    public ResponseEntity<String> notificationPage(@PathVariable Long id) throws IOException { return appPage(id); }

    private ResponseEntity<String> appPage(Long notificationId) throws IOException {
        String nonce=UUID.randomUUID().toString();
        String html = readEmailPage("notification.html", nonce)
                .replace("__NOTIFICATION_ID__", notificationId == null ? "null" : notificationId.toString());
        return page(HttpStatus.OK, html, nonce);
    }

    @GetMapping(value="/email/verify",produces="text/html;charset=UTF-8")
    public ResponseEntity<String> verifyPage() throws IOException {
        return verificationPage(HttpStatus.OK, "check", "이메일 주소 확인", "확인 링크를 확인하고 있어요.");
    }

    @PostMapping(value="/email/verify",produces="text/html;charset=UTF-8")
    public ResponseEntity<String> verify(@RequestParam(defaultValue = "") String token) throws IOException {
        try {
            preferences.verify(token);
        } catch (ResponseStatusException error) {
            if (error.getStatusCode() != HttpStatus.BAD_REQUEST) throw error;
            return verificationPage(HttpStatus.BAD_REQUEST, "invalid", "확인 링크를 사용할 수 없어요",
                    "링크가 만료됐거나 이미 사용됐어요. 이메일 알림 설정에서 확인 상태를 확인하거나 새 메일을 요청해 주세요.");
        }
        return verificationPage(HttpStatus.OK, "confirmed", "이메일 주소 확인 완료",
                "이메일 알림 설정으로 돌아가서 알림을 켜면 제품 변경 소식을 받을 수 있어요.");
    }

    private ResponseEntity<String> verificationPage(HttpStatus status, String view, String title, String message)
            throws IOException {
        String nonce = UUID.randomUUID().toString();
        String html = readEmailPage("verify.html", nonce)
                .replace("__VERIFICATION_VIEW__", view)
                .replace("__VERIFICATION_TITLE__", HtmlUtils.htmlEscape(title))
                .replace("__VERIFICATION_MESSAGE__", HtmlUtils.htmlEscape(message));
        return page(status, html, nonce);
    }

    private String readEmailPage(String filename, String nonce) throws IOException {
        String styles = new ClassPathResource("email/page.css").getContentAsString(StandardCharsets.UTF_8);
        return new ClassPathResource("email/" + filename).getContentAsString(StandardCharsets.UTF_8)
                .replace("__PAGE_STYLES__", styles)
                .replace("__NONCE__", nonce)
                .replace("__PUBLIC_WEB__", HtmlUtils.htmlEscape(publicWeb));
    }

    private ResponseEntity<String> page(HttpStatus status, String html, String nonce) {
        return ResponseEntity.status(status)
                .header("Cache-Control", "no-store")
                .header("Referrer-Policy", "no-referrer")
                .header("Content-Security-Policy", "default-src 'none'; script-src 'nonce-" + nonce
                        + "'; style-src 'nonce-" + nonce + "'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'")
                .body(html);
    }
}
