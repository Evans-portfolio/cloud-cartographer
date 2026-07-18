import http from 'k6/http';
import { sleep, check } from 'k6';

export const options = {
  stages: [
    { duration: '5m', target: 10 },
    { duration: '5m', target: 50 },
    { duration: '5m', target: 100 },
    { duration: '5m', target: 150 },
    { duration: '5m', target: 200 },
    { duration: '5m', target: 200 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.5'],
  },
};

const BASE_URL = __ENV.TARGET_URL || 'http://192.168.49.2:30080';

export default function () {
  const res = http.get(BASE_URL + '/');
  check(res, { 'status is 200': (r) => r.status === 200 });
  sleep(1);
}
