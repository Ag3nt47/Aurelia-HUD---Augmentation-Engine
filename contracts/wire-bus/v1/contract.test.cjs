const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const Ajv = require('ajv/dist/2020');

const validate = new Ajv({ allErrors: true }).compile(require('./message.schema.json'));
const read = (name) => JSON.parse(fs.readFileSync(
  path.join(__dirname, 'fixtures', `${name}.json`), 'utf8',
));

const request = 'context.share.request';
const decision = 'context.share.decision';
const data = 'context.share.data';
const result = 'agent.result';
const error = 'wire.error';
const cases = {
  request: [request],
  approved: [request, decision, data],
  'structured-result': [request, decision, data, result],
  denied: [request, decision],
  'stale-context': [request, decision, error],
  'provider-offline': [request, error],
  'transport-offline': [],
};

test('all fixture files have a test', () => {
  const files = fs.readdirSync(path.join(__dirname, 'fixtures')).sort();
  assert.deepEqual(files, Object.keys(cases).map((name) => `${name}.json`).sort());
});

for (const [name, kinds] of Object.entries(cases)) {
  test(name, () => {
    const { messages, local_outcome: local } = read(name);
    assert.deepEqual(messages.map((message) => message.kind), kinds);
    if (name === 'transport-offline') {
      assert.deepEqual(local, {
        request_id: read('request').messages[0].request_id, code: 'offline',
      });
      return;
    }

    assert.equal(local, undefined);
    const first = messages[0];
    assert.ok(first.expires_at_ms > first.sent_at_ms);
    assert.ok(first.expires_at_ms - first.sent_at_ms <= 120000);
    assert.equal(new Set(messages.map((message) => message.message_id)).size, messages.length);
    let lastSent = first.sent_at_ms;
    for (const message of messages) {
      assert.ok(validate(message), JSON.stringify(validate.errors));
      assert.equal(message.request_id, first.request_id);
      assert.equal(message.expires_at_ms, first.expires_at_ms);
      assert.ok(message.sent_at_ms >= lastSent && message.sent_at_ms < message.expires_at_ms);
      lastSent = message.sent_at_ms;
    }

    const grant = messages.find((message) => message.kind === decision)?.payload;
    if (name === 'denied') assert.deepEqual(grant, { decision: 'denied' });
    if (grant?.decision === 'approved') {
      assert.equal(grant.scope, first.payload.scope);
      assert.equal(grant.topic, first.payload.topic);
    }
    for (const message of messages.filter((item) => item.kind === data || item.kind === result)) {
      assert.equal(grant?.decision, 'approved');
      assert.equal(message.payload.context_id, grant.context_id);
      assert.equal(message.payload.revision, grant.revision);
      if (message.kind === data) {
        assert.equal(message.payload.scope, grant.scope);
        assert.equal(message.payload.topic, grant.topic);
      }
    }
    if (name === 'stale-context') {
      assert.equal(grant.decision, 'approved');
      assert.equal(messages.at(-1).payload.code, 'stale_context');
    }
    if (name === 'provider-offline') assert.equal(messages.at(-1).payload.code, 'offline');
  });
}

test('schema rejects unsupported versions, wrong directions and extra context', () => {
  const messages = read('structured-result').messages;
  assert.equal(validate({ ...messages[0], wire_version: 2 }), false);
  assert.equal(validate({ ...messages[1], sender: 'consilium', recipient: 'aurelia' }), false);
  assert.equal(validate({
    ...messages[2], payload: { ...messages[2].payload, raw_screen_text: 'private' },
  }), false);
  assert.equal(validate({
    ...messages[3], payload: { ...messages[3].payload, command: 'execute' },
  }), false);
  const denied = read('denied').messages[1];
  assert.equal(validate({ ...denied, payload: { ...denied.payload, context_id: messages[1].payload.context_id } }), false);
});
