export declare const ROLE_ADMIN = 1;
export declare const ROLE_OPERATOR = 2;
export declare const ROLE_CLIENT = 3;
export declare const ROLE_NAMES: Record<number, string>;
export declare const ADMIN_EMAIL = "admin@gmail.com";
export declare const ADMIN_PLAIN_PASSWORD = "admin";
export declare const ADMIN_PHONE = "8115323063";
export declare const OTP_API_URL = "https://bulkblaster-global-otp-290441563653.asia-south1.run.app/send-otp";
export declare const OTP_API_KEY: string;
export declare const config: {
    port: number;
    nodeEnv: string;
    mongodbUri: string;
    sessionSecret: string;
    cloudinary: {
        cloudName: string;
        apiKey: string;
        apiSecret: string;
    };
    uploadFolder: string;
    maxContentLength: number;
};
//# sourceMappingURL=index.d.ts.map