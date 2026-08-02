import { describe, expect, it } from "vitest";
import { truncateAddress } from "./address";

describe("truncateAddress", () => {
  it("truncates a base58 address to first…last", () => {
    expect(truncateAddress("86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY")).toBe("86xC…2MMY");
  });

  it("respects a custom char count", () => {
    expect(truncateAddress("86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY", 6)).toBe("86xCnP…po2MMY");
  });

  it("leaves short strings untouched", () => {
    expect(truncateAddress("abc")).toBe("abc");
  });
});
