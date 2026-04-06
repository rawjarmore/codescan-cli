package com.test.service;

import java.util.HashMap;
import java.util.Map;

public class UserService {
    
    // 问题: 使用 MD5 加密密码（不安全）
    public String hashPassword(String password) {
        try {
            java.security.MessageDigest md = java.security.MessageDigest.getInstance("MD5");
            byte[] hash = md.digest(password.getBytes());
            return bytesToHex(hash);
        } catch (Exception e) {
            return null;
        }
    }
    
    // 问题: 使用 RC4 加密（不安全）
    public byte[] encrypt(String data, String key) {
        try {
            javax.crypto.Cipher cipher = javax.crypto.Cipher.getInstance("RC4");
            return cipher.doFinal(data.getBytes());
        } catch (Exception e) {
            return null;
        }
    }
    
    private String bytesToHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder();
        for (byte b : bytes) {
            sb.append(String.format("%02x", b));
        }
        return sb.toString();
    }
}
