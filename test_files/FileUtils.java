package com.test.util;

import java.io.*;

public class FileUtils {
    
    // 问题: 路径遍历漏洞
    public String readFile(String baseDir, String filename) {
        try {
            File file = new File(baseDir + "/" + filename);
            BufferedReader reader = new BufferedReader(new FileReader(file));
            StringBuilder content = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                content.append(line).append("\n");
            }
            reader.close();
            return content.toString();
        } catch (Exception e) {
            return null;
        }
    }
    
    // 问题: 不安全的反序列化
    public Object deserialize(byte[] data) {
        try {
            ObjectInputStream ois = new ObjectInputStream(new ByteArrayInputStream(data));
            return ois.readObject();
        } catch (Exception e) {
            return null;
        }
    }
}
