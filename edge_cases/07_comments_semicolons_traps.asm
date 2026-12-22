/* Multi-line C-style block comment
   spanning several lines with # hash and ; semicolons inside!
   movl $999, %eax; jmp fake_label */
.section .rodata
trap_str1:	.asciz "Hash # inside string; semicolon ; and /* block comment */ markers"
trap_str2:  .ascii "Tab\tSeparated; #not_a_comment /* also literal */\n"

.text
.globl main
main:
	/* Inline block comment */ pushl %ebp; movl %esp, %ebp # trailing hash comment
	movl $10, %eax; addl $20, %eax; subl $5, %eax;	xorl %edx, %edx
l1: l2: l3: nop
	movb $'#', %cl; movb $';', %ch; /* comment between insns */ incl %eax
	cmpl $26, %eax; je done_lbl; movl $0, %eax
done_lbl: leave; movl $1, %eax; xorl %ebx, %ebx; int $0x80
