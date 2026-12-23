/** A stored-only zip with one entry, the smallest file that passes the API's content check for an FCStd. */
const le16 = (v: number) => Buffer.from([v & 255, (v >> 8) & 255]);
const le32 = (v: number) => Buffer.from([v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255]);

function crc32(data: Buffer): number {
  let c = 0xffffffff;
  for (const byte of data) {
    c ^= byte;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  return (c ^ 0xffffffff) >>> 0;
}

export function fcstd(): Buffer {
  const name = Buffer.from("Document.xml");
  const body = Buffer.from("<Document/>");
  const sizes = [le32(crc32(body)), le32(body.length), le32(body.length), le16(name.length), le16(0)];
  const local = Buffer.concat([Buffer.from([0x50, 0x4b, 3, 4, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), ...sizes, name, body]);
  const central = Buffer.concat([Buffer.from([0x50, 0x4b, 1, 2, 20, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), ...sizes, le16(0), le16(0), le16(0), le32(0), le32(0), name]);
  const end = Buffer.concat([Buffer.from([0x50, 0x4b, 5, 6, 0, 0, 0, 0, 1, 0, 1, 0]), le32(central.length), le32(local.length), le16(0)]);
  return Buffer.concat([local, central, end]);
}
