p='/home/<user>/hakios/xnu-kernel-mtk-helio/loader/start.S'
t=open(p).read()
a=t.index('/*\n * crc32_range(crc, va, len)')
b=t.index('/*\n * irq_wait(ticks)')
block=t[a:b]
t=t[:a]+t[b:]
anchor='    vec 0x780\n'
assert t.count(anchor)==1
t=t.replace(anchor, anchor+'\n/* (after the vectors, so that nothing before them moves) */\n'+block.rstrip('\n')+'\n')
open(p,'w').write(t); print('moved')
