.text
.globl main
main:
    xorl %eax, %eax
    movl $1, %ecx
    testl %ecx, %ecx
    jnz   departe_inainte

inapoi_tinta:
    cmpl $2, %eax
    je   iesire_finala

    # Cascade relaxation region: ~126 bytes of instructions + inner long jump
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi
    addl $0x55555555, %edi
    cmpl $0, %ecx
    je   foarte_departe
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi
    addl $0x55555555, %edi
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi
    addl $0x55555555, %edi
    addl $0x11111111, %eax
    addl $0x22222222, %ebx
    addl $0x33333333, %edx
    addl $0x44444444, %esi

departe_inainte:
    incl %eax
    addl $0x12345678, %ebx
    addl $0x12345678, %edx
    addl $0x12345678, %esi
    addl $0x12345678, %edi
    addl $0x12345678, %ebx
    addl $0x12345678, %edx
    addl $0x12345678, %esi
    addl $0x12345678, %edi
    incl %eax
    jmp  inapoi_tinta

foarte_departe:
    movl $99, %eax

iesire_finala:
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
