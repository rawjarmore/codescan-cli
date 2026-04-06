package com.test.controller;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/user")
public class UserController {
    
    // 问题1: 接收用户输入但未验证
    @PostMapping("/login")
    public String login(@RequestParam String username, @RequestParam String password) {
        // 问题2: 直接拼接 SQL
        String sql = "SELECT * FROM users WHERE username='" + username + "' AND password='" + password + "'";
        return "Login: " + sql;
    }
    
    // 问题3: 未验证地址所有权
    @PostMapping("/order")
    public String createOrder(@RequestParam Integer shippingId) {
        // 直接使用 shippingId，未验证是否属于当前用户
        return "Order created with shipping: " + shippingId;
    }
}
