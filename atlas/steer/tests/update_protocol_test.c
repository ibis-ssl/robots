/* 更新エンジンの範囲、再送、確定途中電源断をホスト上のFlashモデルで検証する。 */
#include "ofw.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>
static uint8_t memory[128U * 1024U], image[600];
static unsigned writes, fail_write;
static bool erase(uint32_t address, uint32_t size)
{
  assert(address >= UPDATE_APP_ADDRESS && size <= UPDATE_SETTINGS_ADDRESS - address);
  memset(memory + address - 0x08000000UL, 0xFF, size);
  return true;
}
static bool write(uint32_t address, const uint8_t * data, uint32_t size)
{
  assert(address >= UPDATE_APP_ADDRESS && size <= UPDATE_SETTINGS_ADDRESS - address);
  assert(((address | size) & 7U) == 0U);
  uint8_t * dst = memory + address - 0x08000000UL;
  for (unsigned i = 0; i < size; i += 8U) {
    if (++writes == fail_write) return false;
    for (unsigned j = 0; j < 8; j++) {
      assert(dst[i + j] == 0xFF);
      dst[i + j] = data[i + j];
    }
  }
  return true;
}
static const uint8_t * readFlash(uint32_t address)
{
  assert(address >= 0x08000000UL && address < 0x08020000UL);
  return memory + address - 0x08000000UL;
}
static update_flash_t flash = {erase, write, readFlash};
static void put32(uint8_t * p, uint32_t v)
{
  for (unsigned i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i));
}
static uint8_t control(update_state_t * s, uint8_t opcode, uint32_t arg, uint32_t value)
{
  uint8_t p[8] = {opcode, (uint8_t)arg, (uint8_t)(arg >> 8), (uint8_t)(arg >> 16)}, out[8];
  put32(p + 4, value);
  updateHandle(s, false, p, 8U, out);
  return out[1];
}
static void begin(update_state_t * s)
{
  assert(control(s, UPDATE_TARGET, UPDATE_FORMAT, UPDATE_HARDWARE_ID) == UPDATE_OK);
  assert(control(s, UPDATE_BEGIN, sizeof image, updateCrc32(image, sizeof image)) == UPDATE_OK);
  assert(!updateApplicationValid(&flash));
}
static void dataBlock(update_state_t * s, unsigned offset)
{
  uint8_t block[258], out[8];
  memset(block, 0xFF, sizeof block);
  unsigned n = sizeof image - offset;
  if (n > 256U) n = 256U;
  memcpy(block, image + offset, n);
  assert(control(s, UPDATE_BLOCK, offset, 0) == UPDATE_OK);
  assert(control(s, UPDATE_BLOCK, offset + 1U, 0) == UPDATE_RANGE);
  uint8_t bad_index[8] = {43U, 0U, 0U, 0U, 0U, 0U, 0U, 0U};
  updateHandle(s, true, bad_index, 8U, out);
  assert(out[1] == UPDATE_RANGE);
  updateHandle(s, true, bad_index, 7U, out);
  assert(out[1] == UPDATE_BAD_FRAME);
  assert(control(s, UPDATE_COMMIT, offset, 0) == UPDATE_INCOMPLETE);
  for (unsigned i = 0; i < 43; i++) {
    uint8_t p[8] = {(uint8_t)i, 0};
    memcpy(p + 2, block + 6 * i, 6);
    updateHandle(s, true, p, 8, out);
    assert(out[1] == UPDATE_OK);
    updateHandle(s, true, p, 8, out);
    assert(out[1] == UPDATE_OK);
    p[2] ^= 1U;
    updateHandle(s, true, p, 8, out);
    assert(out[1] == UPDATE_BAD_FRAME);
  }
  assert(control(s, UPDATE_COMMIT, offset, updateCrc32(block, 256) ^ 1U) == UPDATE_CRC);
  assert(control(s, UPDATE_COMMIT, offset, updateCrc32(block, 256)) == UPDATE_OK);
  unsigned saved = writes;
  assert(control(s, UPDATE_COMMIT, offset, updateCrc32(block, 256)) == UPDATE_OK);
  assert(writes == saved);
}
static void completeData(update_state_t * s)
{
  begin(s);
  for (unsigned i = 0; i < sizeof image; i += 256) dataBlock(s, i);
}
static ofw_state_t ofw;
static uint8_t ofwCommand(uint8_t op, uint32_t arg)
{
  uint8_t in[8]={op,33,91}, out[8];
  put32(in+4,arg);
  assert(!ofwHandle(&ofw,32,0x610,in,out));
  assert(ofwHandle(&ofw,33,0x610,in,out));
  assert(out[0]==(op|0x80) && out[2]==33 && out[3]==91);
  assert(!memcmp(out+4,&ofw.image.received,4));
  return out[1];
}
static void testOfw(void)
{
  uint8_t fw[1041]={0}, out[8], enter[8]={'O','F','W','U','P',33,0,91};
  assert(ofwEnter(0x600,enter,1) && !ofwEnter(0x600,enter,0) && !ofwEnter(0x600,enter,2));
  assert(ofwCrc((const uint8_t *)"123456789",9)==0xe3069283U);
  memcpy(fw,image,sizeof image);
  memcpy(fw+0x400,"FWVR",4);
  updateInit(&ofw.image,&flash);
  assert(ofwCommand(2,UPDATE_APP_SIZE+1));
  assert(!ofwCommand(2,sizeof fw));
  assert(ofwCommand(4,0));
  assert(!ofwCommand(3,ofwCrc(fw,sizeof fw)));
  assert(!ofwCommand(4,0));
  assert(ofwCommand(5,0)==3 && !updateApplicationValid(&flash));
  for (unsigned at=0;at<sizeof fw;at+=896) {
    unsigned n=sizeof fw-at;
    if (n>896) n=896;
    for (int pass=0;pass<3;pass++) {
      assert(!ofwCommand(4,at));
      for(unsigned i=0;i<n;i+=7) {
        /* CRC不一致では全破棄し、欠落時の再送では欠けたフレームだけでも補完できる。 */
        if (pass==1 && i==7) continue;
        if (pass==2 && i!=7) continue;
        uint8_t frame[8]={91};
        memcpy(frame+1,fw+at+i,n-i<7?n-i:7);
        assert(!ofwHandle(&ofw,33,0x480+i/7,frame,out));
      }
      assert(ofwCommand(5,ofwCrc(fw+at,n)^(pass==0))==(pass==0?4:pass==1?3:0));
      if (pass<2) assert(ofw.image.received==at);
    }
    assert(!ofwCommand(1,0) && ofw.image.received==at+n);
    assert(ofwCommand(4,at));
  }
  assert(!updateApplicationValid(&flash));
  assert(!ofwCommand(6,0) && !ofwCommand(6,0) && updateApplicationValid(&flash));
  assert(!ofwCommand(7,0) && ofw.image.reboot);
  assert(!memcmp(readFlash(UPDATE_APP_ADDRESS),fw,sizeof fw));
  for (unsigned i=0;i<0x4000;i++) assert(memory[i]==0xa5);
  for (unsigned i=0x1d000;i<sizeof memory;i++) assert(memory[i]==0xa5);
}
int main(void)
{
  memset(memory, 0xA5, sizeof memory);
  memset(image, 0x5A, sizeof image);
  put32(image, 0x20020000UL);
  put32(image + 4, UPDATE_APP_ADDRESS + 9U);
  put32(image + UPDATE_IMAGE_TAG_OFFSET, UPDATE_HARDWARE_ID);
  put32(image + UPDATE_IMAGE_TAG_OFFSET + 4, UPDATE_FORMAT);
  assert(updateCrc32("123456789", 9) == 0xCBF43926UL);
  update_state_t s;
  updateInit(&s, &flash);
  uint8_t out[8];
  updateHandle(&s, false, NULL, 8, out);
  assert(out[1] == UPDATE_BAD_FRAME);
  assert(control(&s, UPDATE_BEGIN, UPDATE_APP_SIZE + 1U, 0) == UPDATE_RANGE);
  assert(control(&s, UPDATE_BEGIN, 7, 0) == UPDATE_RANGE);
  assert(control(&s, UPDATE_BEGIN, sizeof image, 0) == UPDATE_BAD_STATE);
  assert(control(&s, UPDATE_TARGET, UPDATE_FORMAT, 0) == UPDATE_BAD_FRAME);
  assert(control(&s, UPDATE_FINISH, 0, 0) == UPDATE_BAD_STATE);
  assert(control(&s, UPDATE_REBOOT, 0, 0) == UPDATE_BAD_STATE);
  completeData(&s);
  assert(!updateApplicationValid(&flash));
  assert(control(&s, UPDATE_FINISH, 0, 0) == UPDATE_OK);
  assert(updateApplicationValid(&flash));
  memory[0x1c018] ^= 1U; /* CRC-correct app still needs the target hardware metadata. */
  assert(!updateApplicationValid(&flash)); memory[0x1c018] ^= 1U;
  assert(control(&s, UPDATE_FINISH, 0, 0) == UPDATE_OK);
  assert(control(&s, UPDATE_REBOOT, 0, 0) == UPDATE_OK && s.reboot);
  for (unsigned i = 0; i < 0x4000; i++) assert(memory[i] == 0xA5);
  for (unsigned i = 0x1D000; i < sizeof memory; i++) assert(memory[i] == 0xA5);
  for (unsigned failure = 1; failure <= 4; failure++) {
    updateInit(&s, &flash);
    fail_write = 0;
    completeData(&s);
    fail_write = writes + failure;
    assert(control(&s, UPDATE_FINISH, 0, 0) == UPDATE_FLASH);
    assert(!updateApplicationValid(&flash));
    updateInit(&s, &flash);
    assert(control(&s, UPDATE_FINISH, 0, 0) == UPDATE_BAD_STATE);
  }
  fail_write = 0;
  updateInit(&s, &flash);
  begin(&s);
  dataBlock(&s, 0);
  updateInit(&s, &flash);
  assert(!updateApplicationValid(&flash));
  assert(control(&s, UPDATE_BLOCK, 256, 0) == UPDATE_BAD_STATE);
  completeData(&s);
  memory[0x4008] ^= 1U;
  assert(control(&s, UPDATE_FINISH, 0, 0) == UPDATE_CRC);
  assert(!updateApplicationValid(&flash));
  testOfw();
  puts("update protocol: bounds, duplicates, CRC, interrupted transfer and commit passed");
  return 0;
}
