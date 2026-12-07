
import http from "k6/http";
import { check } from "k6";
const BASE_URL = __ENV.BASE_URL || "http://localhost:8081";

const RATE = Number(__ENV.RATE || 1);
const DURATION = __ENV.DURATION || "30s";

export const options = {
    scenarios: {
        mixed_load: {
            executor: "constant-arrival-rate",
            rate: RATE,
            timeUnit: "1s",
            duration: DURATION,
            preAllocatedVUs: 20,
            maxVUs: 100,
        },
    },
};

export function setup() {
    const response = http.post(
        `${BASE_URL}/api/auth/login`,
        JSON.stringify({
            username: "demo",
            password: "demo",
        }),
        {
            headers: {
                "Content-Type": "application/json",
            },
        }
    );

    if (response.status !== 200) {
        throw new Error(`Login failed: HTTP ${response.status}, body: ${response.body}`);
    }

    return {
        token: response.json("access_token"),
    };
}

export default function (data) {
    const params = {
        headers: {
            Authorization: `Bearer ${data.token}`,
        },
    };

    const choice = Math.random();
    let response;

    if (choice < 0.40) {
        response = http.get(
            `${BASE_URL}/api/loans?page=1&size=20`,
            params
        );
        check(response, {
            "loans list: status 200": (r) => r.status === 200,
        });

    } else if (choice < 0.65) {
        response = http.get(
            `${BASE_URL}/api/loans?status=overdue`,
            params
        );
        check(response, {
            "overdue loans: status 200": (r) => r.status === 200,
        });

    } else if (choice < 0.85) {
        response = http.get(
            `${BASE_URL}/api/loans?q=${encodeURIComponent("книга")}`,
            params
        );
        check(response, {
            "book search: status 200": (r) => r.status === 200,
        });

    } else {
        response = http.get(
            `${BASE_URL}/api/loans/1`,
            params
        );
        check(response, {
            "loan details: status 200": (r) => r.status === 200,
        });
    }
}
