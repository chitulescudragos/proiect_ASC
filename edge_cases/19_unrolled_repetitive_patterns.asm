.bss
arr_rep: .space 512

.text
.globl main
main:
    xorl %eax, %eax
    leal arr_rep, %edi
    movl $3, %ecx
    addl %ecx, %eax
    xorl $1, %eax
    movl %eax, (%edi)
    incl %eax
    movl $10, %ecx
    addl %ecx, %eax
    xorl $2, %eax
    movl %eax, 4(%edi)
    incl %eax
    movl $17, %ecx
    addl %ecx, %eax
    xorl $3, %eax
    movl %eax, 8(%edi)
    incl %eax
    movl $24, %ecx
    addl %ecx, %eax
    xorl $4, %eax
    movl %eax, 12(%edi)
    incl %eax
    movl $31, %ecx
    addl %ecx, %eax
    xorl $5, %eax
    movl %eax, 16(%edi)
    incl %eax
    movl $38, %ecx
    addl %ecx, %eax
    xorl $6, %eax
    movl %eax, 20(%edi)
    incl %eax
    movl $45, %ecx
    addl %ecx, %eax
    xorl $7, %eax
    movl %eax, 24(%edi)
    incl %eax
    movl $52, %ecx
    addl %ecx, %eax
    xorl $8, %eax
    movl %eax, 28(%edi)
    incl %eax
    movl $59, %ecx
    addl %ecx, %eax
    xorl $9, %eax
    movl %eax, 32(%edi)
    incl %eax
    movl $66, %ecx
    addl %ecx, %eax
    xorl $10, %eax
    movl %eax, 36(%edi)
    incl %eax
    movl $73, %ecx
    addl %ecx, %eax
    xorl $11, %eax
    movl %eax, 40(%edi)
    incl %eax
    movl $80, %ecx
    addl %ecx, %eax
    xorl $12, %eax
    movl %eax, 44(%edi)
    incl %eax
    movl $87, %ecx
    addl %ecx, %eax
    xorl $13, %eax
    movl %eax, 48(%edi)
    incl %eax
    movl $94, %ecx
    addl %ecx, %eax
    xorl $14, %eax
    movl %eax, 52(%edi)
    incl %eax
    movl $101, %ecx
    addl %ecx, %eax
    xorl $15, %eax
    movl %eax, 56(%edi)
    incl %eax
    movl $108, %ecx
    addl %ecx, %eax
    xorl $16, %eax
    movl %eax, 60(%edi)
    incl %eax
    movl $115, %ecx
    addl %ecx, %eax
    xorl $17, %eax
    movl %eax, 64(%edi)
    incl %eax
    movl $122, %ecx
    addl %ecx, %eax
    xorl $18, %eax
    movl %eax, 68(%edi)
    incl %eax
    movl $129, %ecx
    addl %ecx, %eax
    xorl $19, %eax
    movl %eax, 72(%edi)
    incl %eax
    movl $136, %ecx
    addl %ecx, %eax
    xorl $20, %eax
    movl %eax, 76(%edi)
    incl %eax
    movl $143, %ecx
    addl %ecx, %eax
    xorl $21, %eax
    movl %eax, 80(%edi)
    incl %eax
    movl $150, %ecx
    addl %ecx, %eax
    xorl $22, %eax
    movl %eax, 84(%edi)
    incl %eax
    movl $157, %ecx
    addl %ecx, %eax
    xorl $23, %eax
    movl %eax, 88(%edi)
    incl %eax
    movl $164, %ecx
    addl %ecx, %eax
    xorl $24, %eax
    movl %eax, 92(%edi)
    incl %eax
    movl $171, %ecx
    addl %ecx, %eax
    xorl $25, %eax
    movl %eax, 96(%edi)
    incl %eax
    movl $178, %ecx
    addl %ecx, %eax
    xorl $26, %eax
    movl %eax, 100(%edi)
    incl %eax
    movl $185, %ecx
    addl %ecx, %eax
    xorl $27, %eax
    movl %eax, 104(%edi)
    incl %eax
    movl $192, %ecx
    addl %ecx, %eax
    xorl $28, %eax
    movl %eax, 108(%edi)
    incl %eax
    movl $199, %ecx
    addl %ecx, %eax
    xorl $29, %eax
    movl %eax, 112(%edi)
    incl %eax
    movl $206, %ecx
    addl %ecx, %eax
    xorl $30, %eax
    movl %eax, 116(%edi)
    incl %eax
    movl $213, %ecx
    addl %ecx, %eax
    xorl $31, %eax
    movl %eax, 120(%edi)
    incl %eax
    movl $220, %ecx
    addl %ecx, %eax
    xorl $32, %eax
    movl %eax, 124(%edi)
    incl %eax
    movl $227, %ecx
    addl %ecx, %eax
    xorl $33, %eax
    movl %eax, 128(%edi)
    incl %eax
    movl $234, %ecx
    addl %ecx, %eax
    xorl $34, %eax
    movl %eax, 132(%edi)
    incl %eax
    movl $241, %ecx
    addl %ecx, %eax
    xorl $35, %eax
    movl %eax, 136(%edi)
    incl %eax
    movl $248, %ecx
    addl %ecx, %eax
    xorl $36, %eax
    movl %eax, 140(%edi)
    incl %eax
    movl $255, %ecx
    addl %ecx, %eax
    xorl $37, %eax
    movl %eax, 144(%edi)
    incl %eax
    movl $262, %ecx
    addl %ecx, %eax
    xorl $38, %eax
    movl %eax, 148(%edi)
    incl %eax
    movl $269, %ecx
    addl %ecx, %eax
    xorl $39, %eax
    movl %eax, 152(%edi)
    incl %eax
    movl $276, %ecx
    addl %ecx, %eax
    xorl $40, %eax
    movl %eax, 156(%edi)
    incl %eax
    movl $283, %ecx
    addl %ecx, %eax
    xorl $41, %eax
    movl %eax, 160(%edi)
    incl %eax
    movl $290, %ecx
    addl %ecx, %eax
    xorl $42, %eax
    movl %eax, 164(%edi)
    incl %eax
    movl $297, %ecx
    addl %ecx, %eax
    xorl $43, %eax
    movl %eax, 168(%edi)
    incl %eax
    movl $304, %ecx
    addl %ecx, %eax
    xorl $44, %eax
    movl %eax, 172(%edi)
    incl %eax
    movl $311, %ecx
    addl %ecx, %eax
    xorl $45, %eax
    movl %eax, 176(%edi)
    incl %eax
    movl $318, %ecx
    addl %ecx, %eax
    xorl $46, %eax
    movl %eax, 180(%edi)
    incl %eax
    movl $325, %ecx
    addl %ecx, %eax
    xorl $47, %eax
    movl %eax, 184(%edi)
    incl %eax
    movl $332, %ecx
    addl %ecx, %eax
    xorl $48, %eax
    movl %eax, 188(%edi)
    incl %eax
    movl $339, %ecx
    addl %ecx, %eax
    xorl $49, %eax
    movl %eax, 192(%edi)
    incl %eax
    movl $346, %ecx
    addl %ecx, %eax
    xorl $50, %eax
    movl %eax, 196(%edi)
    incl %eax
    movl $353, %ecx
    addl %ecx, %eax
    xorl $51, %eax
    movl %eax, 200(%edi)
    incl %eax
    movl $360, %ecx
    addl %ecx, %eax
    xorl $52, %eax
    movl %eax, 204(%edi)
    incl %eax
    movl $367, %ecx
    addl %ecx, %eax
    xorl $53, %eax
    movl %eax, 208(%edi)
    incl %eax
    movl $374, %ecx
    addl %ecx, %eax
    xorl $54, %eax
    movl %eax, 212(%edi)
    incl %eax
    movl $381, %ecx
    addl %ecx, %eax
    xorl $55, %eax
    movl %eax, 216(%edi)
    incl %eax
    movl $388, %ecx
    addl %ecx, %eax
    xorl $56, %eax
    movl %eax, 220(%edi)
    incl %eax
    movl $395, %ecx
    addl %ecx, %eax
    xorl $57, %eax
    movl %eax, 224(%edi)
    incl %eax
    movl $402, %ecx
    addl %ecx, %eax
    xorl $58, %eax
    movl %eax, 228(%edi)
    incl %eax
    movl $409, %ecx
    addl %ecx, %eax
    xorl $59, %eax
    movl %eax, 232(%edi)
    incl %eax
    movl $416, %ecx
    addl %ecx, %eax
    xorl $60, %eax
    movl %eax, 236(%edi)
    incl %eax
    movl $423, %ecx
    addl %ecx, %eax
    xorl $61, %eax
    movl %eax, 240(%edi)
    incl %eax
    movl $430, %ecx
    addl %ecx, %eax
    xorl $62, %eax
    movl %eax, 244(%edi)
    incl %eax
    movl $437, %ecx
    addl %ecx, %eax
    xorl $63, %eax
    movl %eax, 248(%edi)
    incl %eax
    movl $444, %ecx
    addl %ecx, %eax
    xorl $64, %eax
    movl %eax, 252(%edi)
    incl %eax
    movl $451, %ecx
    addl %ecx, %eax
    xorl $65, %eax
    movl %eax, 256(%edi)
    incl %eax
    movl $458, %ecx
    addl %ecx, %eax
    xorl $66, %eax
    movl %eax, 260(%edi)
    incl %eax
    movl $465, %ecx
    addl %ecx, %eax
    xorl $67, %eax
    movl %eax, 264(%edi)
    incl %eax
    movl $472, %ecx
    addl %ecx, %eax
    xorl $68, %eax
    movl %eax, 268(%edi)
    incl %eax
    movl $479, %ecx
    addl %ecx, %eax
    xorl $69, %eax
    movl %eax, 272(%edi)
    incl %eax
    movl $486, %ecx
    addl %ecx, %eax
    xorl $70, %eax
    movl %eax, 276(%edi)
    incl %eax
    movl $493, %ecx
    addl %ecx, %eax
    xorl $71, %eax
    movl %eax, 280(%edi)
    incl %eax
    movl $500, %ecx
    addl %ecx, %eax
    xorl $72, %eax
    movl %eax, 284(%edi)
    incl %eax
    movl $507, %ecx
    addl %ecx, %eax
    xorl $73, %eax
    movl %eax, 288(%edi)
    incl %eax
    movl $514, %ecx
    addl %ecx, %eax
    xorl $74, %eax
    movl %eax, 292(%edi)
    incl %eax
    movl $521, %ecx
    addl %ecx, %eax
    xorl $75, %eax
    movl %eax, 296(%edi)
    incl %eax
    movl $528, %ecx
    addl %ecx, %eax
    xorl $76, %eax
    movl %eax, 300(%edi)
    incl %eax
    movl $535, %ecx
    addl %ecx, %eax
    xorl $77, %eax
    movl %eax, 304(%edi)
    incl %eax
    movl $542, %ecx
    addl %ecx, %eax
    xorl $78, %eax
    movl %eax, 308(%edi)
    incl %eax
    movl $549, %ecx
    addl %ecx, %eax
    xorl $79, %eax
    movl %eax, 312(%edi)
    incl %eax
    movl $556, %ecx
    addl %ecx, %eax
    xorl $80, %eax
    movl %eax, 316(%edi)
    incl %eax
    movl $563, %ecx
    addl %ecx, %eax
    xorl $81, %eax
    movl %eax, 320(%edi)
    incl %eax
    movl $570, %ecx
    addl %ecx, %eax
    xorl $82, %eax
    movl %eax, 324(%edi)
    incl %eax
    movl $577, %ecx
    addl %ecx, %eax
    xorl $83, %eax
    movl %eax, 328(%edi)
    incl %eax
    movl $584, %ecx
    addl %ecx, %eax
    xorl $84, %eax
    movl %eax, 332(%edi)
    incl %eax
    movl $591, %ecx
    addl %ecx, %eax
    xorl $85, %eax
    movl %eax, 336(%edi)
    incl %eax
    movl $598, %ecx
    addl %ecx, %eax
    xorl $86, %eax
    movl %eax, 340(%edi)
    incl %eax
    movl $605, %ecx
    addl %ecx, %eax
    xorl $87, %eax
    movl %eax, 344(%edi)
    incl %eax
    movl $612, %ecx
    addl %ecx, %eax
    xorl $88, %eax
    movl %eax, 348(%edi)
    incl %eax
    movl $619, %ecx
    addl %ecx, %eax
    xorl $89, %eax
    movl %eax, 352(%edi)
    incl %eax
    movl $626, %ecx
    addl %ecx, %eax
    xorl $90, %eax
    movl %eax, 356(%edi)
    incl %eax
    movl $633, %ecx
    addl %ecx, %eax
    xorl $91, %eax
    movl %eax, 360(%edi)
    incl %eax
    movl $640, %ecx
    addl %ecx, %eax
    xorl $92, %eax
    movl %eax, 364(%edi)
    incl %eax
    movl $647, %ecx
    addl %ecx, %eax
    xorl $93, %eax
    movl %eax, 368(%edi)
    incl %eax
    movl $654, %ecx
    addl %ecx, %eax
    xorl $94, %eax
    movl %eax, 372(%edi)
    incl %eax
    movl $661, %ecx
    addl %ecx, %eax
    xorl $95, %eax
    movl %eax, 376(%edi)
    incl %eax
    movl $668, %ecx
    addl %ecx, %eax
    xorl $96, %eax
    movl %eax, 380(%edi)
    incl %eax
    movl $675, %ecx
    addl %ecx, %eax
    xorl $97, %eax
    movl %eax, 384(%edi)
    incl %eax
    movl $682, %ecx
    addl %ecx, %eax
    xorl $98, %eax
    movl %eax, 388(%edi)
    incl %eax
    movl $689, %ecx
    addl %ecx, %eax
    xorl $99, %eax
    movl %eax, 392(%edi)
    incl %eax
    movl $696, %ecx
    addl %ecx, %eax
    xorl $100, %eax
    movl %eax, 396(%edi)
    incl %eax
    movl $703, %ecx
    addl %ecx, %eax
    xorl $101, %eax
    movl %eax, 400(%edi)
    incl %eax
    movl $710, %ecx
    addl %ecx, %eax
    xorl $102, %eax
    movl %eax, 404(%edi)
    incl %eax
    movl $717, %ecx
    addl %ecx, %eax
    xorl $103, %eax
    movl %eax, 408(%edi)
    incl %eax
    movl $724, %ecx
    addl %ecx, %eax
    xorl $104, %eax
    movl %eax, 412(%edi)
    incl %eax
    movl $731, %ecx
    addl %ecx, %eax
    xorl $105, %eax
    movl %eax, 416(%edi)
    incl %eax
    movl $738, %ecx
    addl %ecx, %eax
    xorl $106, %eax
    movl %eax, 420(%edi)
    incl %eax
    movl $745, %ecx
    addl %ecx, %eax
    xorl $107, %eax
    movl %eax, 424(%edi)
    incl %eax
    movl $752, %ecx
    addl %ecx, %eax
    xorl $108, %eax
    movl %eax, 428(%edi)
    incl %eax
    movl $759, %ecx
    addl %ecx, %eax
    xorl $109, %eax
    movl %eax, 432(%edi)
    incl %eax
    movl $766, %ecx
    addl %ecx, %eax
    xorl $110, %eax
    movl %eax, 436(%edi)
    incl %eax
    movl $773, %ecx
    addl %ecx, %eax
    xorl $111, %eax
    movl %eax, 440(%edi)
    incl %eax
    movl $780, %ecx
    addl %ecx, %eax
    xorl $112, %eax
    movl %eax, 444(%edi)
    incl %eax
    movl $787, %ecx
    addl %ecx, %eax
    xorl $113, %eax
    movl %eax, 448(%edi)
    incl %eax
    movl $794, %ecx
    addl %ecx, %eax
    xorl $114, %eax
    movl %eax, 452(%edi)
    incl %eax
    movl $801, %ecx
    addl %ecx, %eax
    xorl $115, %eax
    movl %eax, 456(%edi)
    incl %eax
    movl $808, %ecx
    addl %ecx, %eax
    xorl $116, %eax
    movl %eax, 460(%edi)
    incl %eax
    movl $815, %ecx
    addl %ecx, %eax
    xorl $117, %eax
    movl %eax, 464(%edi)
    incl %eax
    movl $822, %ecx
    addl %ecx, %eax
    xorl $118, %eax
    movl %eax, 468(%edi)
    incl %eax
    movl $829, %ecx
    addl %ecx, %eax
    xorl $119, %eax
    movl %eax, 472(%edi)
    incl %eax
    movl $836, %ecx
    addl %ecx, %eax
    xorl $120, %eax
    movl %eax, 476(%edi)
    incl %eax
    movl $843, %ecx
    addl %ecx, %eax
    xorl $121, %eax
    movl %eax, 480(%edi)
    incl %eax
    movl $850, %ecx
    addl %ecx, %eax
    xorl $122, %eax
    movl %eax, 484(%edi)
    incl %eax
    movl $857, %ecx
    addl %ecx, %eax
    xorl $123, %eax
    movl %eax, 488(%edi)
    incl %eax
    movl $864, %ecx
    addl %ecx, %eax
    xorl $124, %eax
    movl %eax, 492(%edi)
    incl %eax
    movl $871, %ecx
    addl %ecx, %eax
    xorl $125, %eax
    movl %eax, 496(%edi)
    incl %eax
    movl $878, %ecx
    addl %ecx, %eax
    xorl $126, %eax
    movl %eax, 500(%edi)
    incl %eax
    movl $885, %ecx
    addl %ecx, %eax
    xorl $127, %eax
    movl %eax, 504(%edi)
    incl %eax
    movl $892, %ecx
    addl %ecx, %eax
    xorl $128, %eax
    movl %eax, 508(%edi)
    incl %eax
    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
