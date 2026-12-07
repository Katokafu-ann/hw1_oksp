
import http from "k6/http";
import { check } from "k6";
const BASE_URL = __ENV.BASE_URL || "http://localhost:8081";


export const options = {
    scenarios: {
        summary_load: {
            executor: "constant-arrival-rate",
            rate: Number(__ENV.RATE || 1),
            timeUnit: "1s",
            duration: __ENV.DURATION || "15s",
            preAllocatedVUs: 10,
            maxVUs: 30,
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
        throw new Error(`Login failed: HTTP ${response.status}`);
    }

    return {
        token: response.json("access_token"),
    };
}

export default function (data) {
    const response = http.get(`${BASE_URL}/api/summary`, {
        headers: {
            Authorization: `Bearer ${data.token}`,
        },
    });

    check(response, {
        "summary: status 200": (r) => r.status === 200,
    });
}

